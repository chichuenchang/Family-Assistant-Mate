# tests/test_read_log.py — read_log：回读调试日志（条目分组、过滤、轮转、截断、成员闸门）
import json
from pathlib import Path

import pytest

import debug_log
import members
import skill_registry


def write(d: Path, name: str, *lines: str) -> None:
    (d / name).write_text("\n".join(lines) + "\n", encoding="utf-8")


@pytest.fixture
def logs(tmp_path):
    write(tmp_path, "bot_debug.log.1",
          "2026-12-01 10:00:00 [DEBUG] fam.agent: 旧条目 alpha")
    write(tmp_path, "bot_debug.log",
          "2026-12-01 14:41:16 [DEBUG] fam.agent: 工具 browse 开始",
          "2026-12-01 14:50:14 [WARNING] fam.browser: 收尾空正文 finish=stop",
          "Traceback (most recent call last):",
          "  File \"x.py\", line 1",
          "2026-12-01 14:55:16 [DEBUG] fam.wechat: sendmessage ok")
    return tmp_path


def test_recent_entries_oldest_first(logs):
    out = debug_log.read(limit=2, state_dir=logs)
    assert out.index("收尾空正文") < out.index("sendmessage ok") and "browse 开始" not in out


def test_continuation_lines_stay_with_entry(logs):
    out = debug_log.read(query="收尾空正文", state_dir=logs)
    assert "Traceback" in out and "line 1" in out and "sendmessage" not in out


def test_query_is_case_insensitive_and_spans_rotated_file(logs):
    out = debug_log.read(query="ALPHA", state_dir=logs)
    assert "旧条目 alpha" in out


def test_since_full_and_clock_only(logs):
    assert "browse 开始" not in debug_log.read(since="2026-12-01 14:45", state_dir=logs)
    out = debug_log.read(since="14:45", state_dir=logs, today="2026-12-01")
    assert "收尾空正文" in out and "browse 开始" not in out and "alpha" not in out


def test_since_single_digit_hour(tmp_path):
    write(tmp_path, "bot_debug.log",
          "2026-12-01 09:10:00 [DEBUG] fam.agent: early",
          "2026-12-01 09:40:00 [DEBUG] fam.agent: late")
    out = debug_log.read(since="9:30", state_dir=tmp_path, today="2026-12-01")
    assert "late" in out and "early" not in out


@pytest.mark.parametrize("bad", ["昨天", "2026-13-01 10:00", "25:00"])
def test_bad_since_is_error(logs, bad):
    assert debug_log.read(since=bad, state_dir=logs).startswith("[错误]")


def test_no_match_and_no_file(logs, tmp_path):
    assert "没有匹配" in debug_log.read(query="zzz", state_dir=logs)
    assert "没有匹配" in debug_log.read(state_dir=tmp_path / "missing")


def test_long_entry_truncated_and_total_capped(tmp_path):
    big = "x" * (debug_log.ENTRY_CHARS * 3)
    write(tmp_path, "bot_debug.log",
          *[f"2026-12-01 10:00:{i:02d} [DEBUG] fam.agent: {i} {big}" for i in range(60)])
    out = debug_log.read(limit=debug_log.MAX_LIMIT, state_dir=tmp_path)
    assert len(out) <= debug_log.TOTAL_CHARS + 200
    assert "fam.agent: 59 " in out and "fam.agent: 0 " not in out


def test_limit_clamped(logs):
    assert debug_log.read(limit=0, state_dir=logs).count("2026-12-01") == 1
    assert debug_log.read(limit="abc", state_dir=logs).count("2026-12-01") >= 1


# ── 工具：成员闸门 + 注册声明 ──

@pytest.fixture
def members_file(tmp_path, monkeypatch):
    p = tmp_path / "members.json"
    p.write_text(json.dumps({"Admin": {"log": True}, "Kid": {}}), encoding="utf-8")
    monkeypatch.setattr(members, "MEMBERS_PATH", p)
    return p


def test_tool_refuses_member_without_flag(members_file):
    reg = skill_registry.load()
    assert reg.tool_map["read_log"]({"member": "Kid"}).startswith("[错误]")


def test_tool_reads_for_flagged_member(members_file, logs, monkeypatch):
    monkeypatch.setattr(debug_log, "_state_dir", lambda: logs)
    reg = skill_registry.load()
    assert "sendmessage ok" in reg.tool_map["read_log"]({"member": "Admin"})


def test_tool_is_member_locked_and_fenced():
    reg = skill_registry.load()
    assert "read_log" in reg.member_locked and "read_log" in reg.untrusted_tools


def test_writer_datefmt_matches_entry_splitter():
    import time
    stamp = time.strftime(debug_log.LOG_DATEFMT)
    assert debug_log._TS.match(f"{stamp} [DEBUG] fam: x").group(1) == stamp
