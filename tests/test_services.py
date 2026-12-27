import json
import time
from datetime import datetime, timedelta, timezone

import pytest
from PyQt6.QtCore import QMimeData, QRectF

import config
from services import activities, agents_service as ag, ai_service, clipboard_service, github_service, weather_service
from services.alerts import in_quiet_hours
from services.find_service import find_matches
from services.lyrics_service import line_at, parse_lrc


def test_quiet_hours_past_midnight():
    friday = datetime(2026, 12, 25, 23, 0)
    assert in_quiet_hours(friday, "22:00", "08:00", [4])
    assert in_quiet_hours(friday + timedelta(hours=8), "22:00", "08:00", [4])  # Saturday 07:00, began on Friday
    assert not in_quiet_hours(friday + timedelta(hours=9), "22:00", "08:00", [4])
    assert not in_quiet_hours(friday, "22:00", "08:00", [5])
    assert in_quiet_hours(datetime(2026, 12, 25, 13), "12:00", "14:00", [4])


def test_activity_validation():
    a = activities.parse({"title": " Build ", "progress": 3, "color": "red", "action": "file:///c:/x", "priority": 500})
    assert (a["title"], a["progress"], a["color"], a["action"], a["priority"]) == ("Build", 1.0, None, None, 99)
    for bad in ({}, [], {"title": 5}, {"progress": "x"}, {"progress": True}, {"progress": float("nan")}):
        with pytest.raises(ValueError):
            activities.parse(bad)


def test_lyrics():
    lines = parse_lrc("[ti:x]\n[00:10.50][01:00]Again\n[00:05]First\nno time")
    assert lines == [(5, "First"), (10.5, "Again"), (60, "Again")]
    assert [line_at(lines, t) for t in (0, 5, 30)] == ["", "First", "Again"]


def test_find_spans_words_and_ignores_accents():
    line = [("Olá", QRectF(0, 0, 30, 10)), ("São", QRectF(40, 0, 30, 10)), ("Paulo", QRectF(80, 0, 50, 10))]
    (box,) = find_matches([line], "sao PAU")
    assert box.left() == 40 and round(box.right()) == 110
    assert len(find_matches([line], "a")) == 3
    assert find_matches([line], "  ") == []


def test_weather_shape_and_rain():
    hours = [f"2026-12-27T{h:02d}:00" for h in range(24)]
    raw = {"current": {"time": "2026-12-27T14:15", "temperature_2m": 8, "apparent_temperature": 6, "weather_code": 3, "is_day": 1},
           "hourly": {"time": hours, "temperature_2m": [5] * 24, "is_day": [1] * 24, "weather_code": [3] * 24,
                      "precipitation_probability": [0] * 16 + [80] + [None] * 7},
           "daily": {"time": ["2026-12-27"], "temperature_2m_max": [9], "temperature_2m_min": [2],
                     "precipitation_probability_max": [None], "weather_code": [61]}}
    d = weather_service.shape(raw)
    assert d["hours"][0]["time"].endswith("14:00") and len(d["hours"]) == 10
    assert weather_service.upcoming_rain(d)["time"].endswith("16:00")
    d["code"] = 61
    assert weather_service.upcoming_rain(d) is None  # it rains already


def test_github_rows():
    assert github_service.parse_repo("https://github.com/python/cpython.git") == "python/cpython"
    assert github_service.parse_repo("not a repo") is None
    issue = {"id": 1, "title": "t", "number": 4, "html_url": "u", "user": None, "created_at": "2026"}
    assert [r["ref"] for r in github_service.shape("issues", [issue, {**issue, "pull_request": {}}])] == ["#4"]


def test_calendar_repeats_and_call_link():
    from services.calendar_service import events_between
    ics = b"""BEGIN:VCALENDAR
VERSION:2.0
PRODID:x
BEGIN:VEVENT
UID:1
SUMMARY:Standup
DTSTART:20261221T090000Z
DTEND:20261221T091500Z
RRULE:FREQ=DAILY;COUNT=5
DESCRIPTION:Join https://us02web.zoom.us/j/123?pwd=a now
END:VEVENT
BEGIN:VEVENT
UID:2
SUMMARY:Holiday
DTSTART;VALUE=DATE:20261225
END:VEVENT
END:VCALENDAR
"""
    start = datetime(2026, 12, 20, tzinfo=timezone.utc)
    events = events_between(ics, start, start + timedelta(days=10))
    assert [e["title"] for e in events].count("Standup") == 5
    assert events[0]["call"] == "https://us02web.zoom.us/j/123?pwd=a"
    assert next(e for e in events if e["title"] == "Holiday")["all_day"]


def test_clipboard_skips_secrets():
    mime = QMimeData()
    mime.setText("hunter2")
    assert not clipboard_service.is_secret(mime)
    mime.setData('application/x-qt-windows-mime;value="ExcludeClipboardContentFromMonitorProcessing"', b"1")
    assert clipboard_service.is_secret(mime)
    history = QMimeData()
    history.setData('application/x-qt-windows-mime;value="CanIncludeInClipboardHistory"', b"\0\0\0\0")
    assert clipboard_service.is_secret(history)


@pytest.mark.parametrize("provider,answer", [
    ("gemini", {"candidates": [{"content": {"parts": [{"text": "hi"}]}}]}),
    ("claude", {"content": [{"type": "thinking", "thinking": "x"}, {"type": "text", "text": "hi"}]}),
    ("openai", {"choices": [{"message": {"content": "hi"}}]}),
    ("ollama", {"message": {"content": "hi"}})])
def test_ai_requests(provider, answer):
    c = config.ConfigManager()
    c.set("gemini_api_key", "SECRET")
    url, _, body = ai_service.build_request(provider, c, [("user", "a"), ("assistant", "b")], "now", b"jpg")
    assert "SECRET" not in url and "anBn" in json.dumps(body)
    assert ai_service.read_answer(provider, answer) == "hi"
    with pytest.raises(ai_service.AIError):
        ai_service.read_answer(provider, {})


def _write(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.writelines(json.dumps(r) + "\n" for r in rows)


def _iso(t):
    return datetime.fromtimestamp(t, timezone.utc).isoformat().replace("+00:00", "Z")


def test_claude_transcript(tmp_path):
    now = time.time()
    path = tmp_path / "claude/projects/p/abc.jsonl"

    def assistant(mid, content, stop):
        return {"type": "assistant", "timestamp": _iso(now), "cwd": "C:\\code\\api", "message": {
            "id": mid, "model": "m", "stop_reason": stop, "content": content,
            "usage": {"input_tokens": 1, "output_tokens": 10, "cache_read_input_tokens": 100}}}
    tool = [{"type": "tool_use", "name": "Edit", "input": {"file_path": "C:\\code\\api\\main.py"}}]
    _write(path, [{"type": "user", "timestamp": _iso(now - 5), "cwd": "C:\\code\\api", "message": {"content": "Fix it"}},
                  assistant("m1", tool, "tool_use"), assistant("m1", tool, "tool_use")])
    s = ag.Scanner()
    r = s.scan(now)
    (x,) = r["sessions"]
    assert (x["project"], x["state"], x["action"], x["prompt"]) == ("api", "working", "Editing main.py", "Fix it")
    assert r["usage"]["claude"]["today"] == 111  # the repeated line of one message counts once
    assert s.scan(now + 3600)["sessions"][0]["state"] == "idle"
    with open(path, "a") as f:
        f.write('{"type": "assist')  # a line that is still being written
    _write(path.parent / "abc/subagents/x.jsonl", [assistant("m9", [], "end_turn")])
    s.scan(now)
    with open(path, "a") as f:
        f.write('ant"}\n')
    _write(path, [assistant("m2", [{"type": "text", "text": "Done"}], "end_turn")])
    r = s.scan(now)
    assert len(r["sessions"]) == 1 and r["sessions"][0]["state"] == "done" and r["sessions"][0]["reply"] == "Done"
    assert r["usage"]["claude"]["responses"] == 3


def test_codex_transcript(tmp_path):
    now = time.time()

    def ev(kind, **p):
        return {"timestamp": _iso(now), "type": "event_msg", "payload": {"type": kind, **p}}

    def tokens(i, o):
        return ev("token_count", info={"total_token_usage": {"input_tokens": i, "output_tokens": o, "cached_input_tokens": 0}},
                  rate_limits={"primary": {"used_percent": 40, "window_minutes": 300}})
    _write(tmp_path / "codex/sessions/2026/12/27/rollout-1.jsonl", [
        {"timestamp": _iso(now), "type": "session_meta", "payload": {"id": "1", "cwd": "/code/cli"}},
        ev("user_message", message="Go"), tokens(100, 10), tokens(150, 30),
        {"timestamp": _iso(now), "type": "response_item", "payload": {
            "type": "function_call", "name": "shell", "arguments": '{"command": ["cargo", "test"]}'}}])
    r = ag.Scanner().scan(now)
    assert r["sessions"][0]["action"] == "Running cargo test"
    assert r["usage"]["codex"]["today"] == 180 and r["limits"]["primary"]["used_percent"] == 40


def test_integration_keeps_other_hooks(tmp_path):
    path = tmp_path / "claude/settings.json"
    path.parent.mkdir()
    before = {"model": "x", "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "beep"}]}]}}
    path.write_text(json.dumps(before))
    ag.set_integration(True)
    ag.set_integration(True)
    assert ag.integration_enabled()
    assert len(json.loads(path.read_text())["hooks"]["Stop"]) == 2  # mine once, theirs once
    ag.set_integration(False)
    assert json.loads(path.read_text()) == before
    assert list(path.parent.glob("*.bak"))
    path.write_text("{broken")
    with pytest.raises(ValueError):
        ag.set_integration(True)
    assert path.read_text() == "{broken"


def test_broken_config_is_kept(tmp_path):
    folder = tmp_path / "island"
    folder.mkdir()
    (folder / "config.json").write_text('{"gemini_api_key": "k",}')
    assert config.ConfigManager().get("theme") == "obsidian"
    assert (folder / "config.broken.json").exists()


def test_old_config_still_loads(tmp_path):
    folder = tmp_path / "island"
    folder.mkdir()
    (folder / "config.json").write_text(json.dumps({
        "theme": "nord", "compact_width": 200, "active_ai_model": "gemini-1.5-flash", "ollama_model": "llama3"}))
    c = config.ConfigManager()
    assert c.get("theme") == "nord" and c.get("gemini_model") == "gemini-flash-latest"
