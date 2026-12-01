"""调试日志格式的单一来源（agent_core 写，read_log 读）+ read_log 后端。

条目 = 时间戳行 + 其后续行（思考链、traceback）。只读最近两份（本份 + .1），更早的很少需要。
"""

from __future__ import annotations

import datetime as _dt
import re
from pathlib import Path

import paths as _paths

LOG_NAME = "bot_debug.log"
LOG_MAX_BYTES = 2 * 1024 * 1024    # 单份；共 1 + LOG_BACKUPS 份
LOG_BACKUPS = 3
LOG_DATEFMT = "%Y-%m-%d %H:%M:%S"  # _TS 按此格式切条目
READ_MB = 2 * LOG_MAX_BYTES >> 20  # read_log 读到的量
MAX_LIMIT = 200
ENTRY_CHARS = 800      # 单条截断（长思考链 / 网页原文）
TOTAL_CHARS = 15000    # 总量封顶，超了先丢最旧的
_TS = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) ")
_SINCE_FORMATS = ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%H:%M:%S", "%H:%M")


def _state_dir() -> Path:
    return _paths.state_file(LOG_NAME).parent


def _entries(d: Path) -> list[tuple[str, str]]:
    """[(时间戳, 整条文本)]，旧在前。"""
    out: list[tuple[str, list[str]]] = []
    for p in (d / f"{LOG_NAME}.1", d / LOG_NAME):
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for line in text.splitlines():
            m = _TS.match(line)
            if m:
                out.append((m.group(1), [line]))
            elif out:
                out[-1][1].append(line)
    return [(ts, "\n".join(lines)) for ts, lines in out]


def _since_key(since: str, today: str) -> str | None:
    """规范成 LOG_DATEFMT（可与条目时间戳按字符串比较）；空 = ""；格式错 = None。只给钟点 = today。"""
    since = since.strip()
    if not since:
        return ""
    for f in _SINCE_FORMATS:
        try:
            t = _dt.datetime.strptime(since, f)
        except ValueError:
            continue
        if "%Y" not in f:
            t = _dt.datetime.combine(_dt.date.fromisoformat(today), t.time())
        return t.strftime(LOG_DATEFMT)
    return None


def read(query: str = "", since: str = "", limit=50, *, state_dir: Path | None = None,
         today: str | None = None) -> str:
    since_key = _since_key(str(since or ""), today or _dt.date.today().isoformat())
    if since_key is None:
        return "[错误] since 格式应为 HH:MM（今天）或 YYYY-MM-DD HH:MM"
    try:
        limit = min(max(int(limit), 1), MAX_LIMIT)
    except (TypeError, ValueError):
        limit = 50
    q = str(query or "").strip().lower()
    hits = [t for ts, t in _entries(state_dir or _state_dir())
            if ts >= since_key and (not q or q in t.lower())]
    if not hits:
        return "日志里没有匹配的条目。"
    shown = [t if len(t) <= ENTRY_CHARS else t[:ENTRY_CHARS] + "…（截断）" for t in hits[-limit:]]
    total = sum(len(t) + 1 for t in shown)
    while len(shown) > 1 and total > TOTAL_CHARS:
        total -= len(shown.pop(0)) + 1
    return f"匹配 {len(hits)} 条，显示最近 {len(shown)} 条（旧在前）：\n" + "\n".join(shown)
