"""Agent_Runtime 自带工具的 manifest（契约见 skill_registry.py）。

- knowking：懂王舆情桥，后台跑；代码注入 __channel/__user（LLM 拿不到也不该拿）
- send_file：把 data 内文件发给用户（闸门 tool_runtime.resolve_sendable）
- chat_history：回读本用户长期对话存档（chat_archive）；代码注入 __channel/__user，读不到别人的
- read_log：回读调试日志（debug_log）；日志含全家消息，仅 members.json "log": true 的成员可读
"""

from __future__ import annotations


import chat_archive
import debug_log
import knowking_jobs as _knowking
import members
import tool_runtime as rt
from tool_runtime import fn, int_, s

ORDER = 90


def tool_knowking(args):
    """懂王：跨社交平台舆情搜集。后台跑（数分钟），出报告后由传输层推给发起人。
    仅在正式频道（注入了 __channel/__user 上下文）可用。"""
    topic = (args.get("topic") or "").strip()
    if not topic:
        return "[错误] 缺少查询主题"
    channel = args.get("__channel", "")
    user = args.get("__user", "")
    if not (channel and user):
        return "[错误] KnowKing 仅在微信/Telegram 频道可用，当前无频道上下文（如本地测试）。"
    _job_id, ack = _knowking.submit(topic, channel, user, args.get("member", ""))
    return ack


def tool_send_file(args):
    rel = rt.resolve_sendable(args.get("path", ""), args.get("member", ""))
    return rel if rel else "[错误] 路径不允许或文件不存在"


def tool_chat_history(args):
    user = args.get("__user", "")
    if not user:
        return "[错误] 当前无用户上下文"
    try:
        limit = int(args.get("limit") or 20)
    except (TypeError, ValueError):
        limit = 20
    return chat_archive.read(args.get("__channel", ""), user,
                             str(args.get("query") or ""), limit)


def tool_read_log(args):
    """日志含全家消息：只给 members.json 标 "log": true 的成员（member 由代码注入）。"""
    if (members.load_members().get(args.get("member", "")) or {}).get("log") is not True:
        return '[错误] 只有 members.json 里标了 "log": true 的成员能读运行日志'
    return debug_log.read(str(args.get("query") or ""), str(args.get("since") or ""),
                          args.get("limit") or 50)


TOOLS = {"knowking": tool_knowking, "send_file": tool_send_file,
         "chat_history": tool_chat_history, "read_log": tool_read_log}
FAST_TICKS = [_knowking.poll_and_deliver]

MEMBER_LOCKED = {"send_file", "read_log"}
CONTEXT_TOOLS = {"knowking", "chat_history"}
UNTRUSTED_TOOLS = {"chat_history", "read_log"}   # 旧回复/日志可能转述过网页/OCR 原文
DOC_TOOLS = {"send_file"}

SCHEMAS = [
    fn("send_file", "把 data 目录内的一个文件发给用户（path 为 data 相对路径）。"
       "只能发家庭共享文件或你自己的文件", {
        "path": s("文件的 data 相对路径"),
    }, ["path"]),
    fn("knowking", "懂王（KnowKing / kk）：跨社交平台（YouTube/X/Reddit/TikTok/Instagram/"
       "Bilibili/Zhihu）搜集\"大家在怎么说某话题\"，出中立第三方舆情报告。"
       "**仅当用户明确说出触发词 knowking / kk / 懂王 时才用**（如\"用 knowking 查 X\""
       "\"kk 一下大家怎么看 X\"）；普通查事实/新闻/股价仍用 web_search，不要用它。"
       "耗时数分钟，后台运行，出报告会自动推送给用户——你只需把本工具返回的\"已开始\"提示原样转达，"
       "不要等待、不要编造报告内容。", {
        "topic": s("要查的主题：去掉 knowking/kk/懂王 触发词，保留真正要查的内容 + 用户给的额外背景/角度/时间范围"),
    }, ["topic"]),
    fn("chat_history", "回读与本用户的历史对话（长期存档，含已因闲置/清除/超长移出你上下文的，"
       "也含最近几轮）。每轮带时间、用户原话、来件路径（可交 view_image/ocr_read，可能已归档移走）和你的最终回复。", {
        "query": s("可选关键词，只返回问或答含该词的轮；留空 = 最近几轮"),
        "limit": {"type": "integer", "description": "最多返回几轮，默认 20，上限 50"},
    }, []),
    fn("read_log", "读本机器人自己的运行调试日志（bot_debug.log，最近约 4 MB）：工具调用、LLM 结束原因、"
       "浏览任务过程、报错 traceback。用户问某任务为什么失败/没结果/卡住时用，先按时间或关键词缩小范围", {
        "query": s("可选关键词（不分大小写），如 browse、Traceback、收尾空正文"),
        "since": s("可选起始时间：HH:MM（今天）或 YYYY-MM-DD HH:MM"),
        "limit": int_(f"最多返回几条，默认 50，上限 {debug_log.MAX_LIMIT}"),
    }, []),
]

PROMPT_RULES = [
    "用户提到上下文里找不到的更早内容 → chat_history 回读；回读不到就如实说",
    "用户问任务为什么失败/没报告/没回音 → read_log 查运行日志，据实说原因，别猜",
]
