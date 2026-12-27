import json
import socket
import threading
import time

import pytest
import requests

from styles import THEMES


@pytest.fixture
def url(island):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    assert island.hub.api.start(port)
    return f"http://127.0.0.1:{port}"


def in_background(fn):
    out = []
    threading.Thread(target=lambda: out.append(fn()), daemon=True).start()
    return out


def test_every_panel_in_every_theme(island, app):
    island.expand()
    island.finish()
    for key in THEMES:
        island.set_theme(key)
        for m in list(island.modules) + [None]:
            island.switch(m)
            island.finish()
            app.processEvents()
            assert not island.grab().isNull()
            assert island.view.isVisible()


def test_open_and_close(island, spin):
    island.expand("weather")
    assert spin(lambda: island.view.isVisible() and not island.anim.isActive())
    assert round(island.w.value) == 610 and island.snapshot is None
    island.collapse()
    assert spin(lambda: not island.anim.isActive())
    assert not island.view.isVisible() and island.h.value == 40
    island.tuck()
    assert spin(lambda: not island.isVisible())
    island.untuck()
    assert island.isVisible()


def test_quick_reopen_does_not_get_stuck(island, spin):
    for _ in range(4):
        island.expand()
        spin(lambda: False, .05)
        island.collapse()
        spin(lambda: False, .05)
    island.expand()
    assert spin(lambda: island.view.isVisible())


def test_bottom_and_notch(island, app):
    for position, notch in (("bottom", False), ("top", True)):
        island.config.set("position", position)
        island.config.set("notch_mode", notch)
        island.hub.look_changed.emit()
        island.finish()
        r = island.island_rect()
        assert (r.top() == 0) if notch else (r.bottom() == island.height() - 8)
        app.processEvents()
        island.grab()


def test_settings_pages(island, app):
    from ui.settings_window import SettingsWindow
    for key, _, _ in SettingsWindow.PAGES:
        w = SettingsWindow(island.hub, key)
        w.show()
        app.processEvents()
        assert not w.grab().isNull()
        w.close()
    app.processEvents()
    island.set_theme("nord")  # closed windows must not be restyled


def test_disabled_module_leaves(island):
    island.expand("music")
    island.config.set("disabled_modules", ["music"])
    island.hub.modules_changed.emit()
    assert island.current != "music" and "music" not in [m.id for m in island.tabs()]


def test_quiet_alerts_wait(island):
    a = island.hub.alerts
    a.set_focus_mode(True)
    a.push("Later")
    assert island.alert is None and a.unread == 1
    a.push("Permission", permission=True)
    assert island.alert["title"] == "Permission"
    island._alert_over()
    a.set_focus_mode(False)
    assert island.alert["title"] == "Later"


def test_api(island, url, spin):
    got = in_background(lambda: requests.post(url + "/activity", json={"id": "b", "title": "Build", "progress": .4}))
    assert spin(lambda: got and "b" in island.hub.activities.items)
    assert island.line["title"] == "Build"
    assert requests.get(url + "/status").json()["activities"][0]["progress"] == .4
    assert requests.delete(url + "/activity/b").status_code == 200
    assert spin(lambda: not island.hub.activities.items)
    assert requests.delete(url + "/activity/b").status_code == 404
    assert requests.post(url + "/notify", data="nope").status_code == 400
    assert requests.post(url + "/notify", json={"title": "Hello"}).status_code == 200
    assert spin(lambda: island.alert and island.alert["title"] == "Hello")


def test_api_refuses_web_pages(island, url):
    body = json.dumps({"title": "x"})
    assert requests.post(url + "/notify", data=body, headers={"Origin": "https://evil.example"}).status_code == 403
    assert requests.get(url + "/status", headers={"Host": "evil.example"}).status_code == 403


ASK = {"hook_event_name": "PermissionRequest", "session_id": "s", "cwd": "C:/code/api", "tool_name": "Bash",
       "tool_input": {"command": "rm -rf build"}, "permission_suggestions": [{"type": "addRules"}]}


@pytest.mark.parametrize("answer", ["allow", "always", "deny"])
def test_permission_from_the_island(island, url, spin, answer):
    got = in_background(lambda: requests.post(url + "/claude/hook", json=ASK, timeout=10))
    agents = island.hub.agents
    assert spin(lambda: agents.permissions)
    assert island.line["alert"] and "permission" in island.line["title"]
    island.expand()
    assert island.current == "agents"
    agents.permissions[0].resolve(answer)
    assert spin(lambda: got and not agents.permissions)
    d = got[0].json()["hookSpecificOutput"]["decision"]
    assert d["behavior"] == ("deny" if answer == "deny" else "allow")
    assert ("updatedPermissions" in d) == (answer == "always")


def test_permission_answered_in_the_terminal(island, url, spin):
    """Claude Code drops the connection when the question is answered somewhere else."""
    port = int(url.rsplit(":", 1)[1])
    body = json.dumps(ASK).encode()
    s = socket.create_connection(("127.0.0.1", port))
    s.sendall(b"POST /claude/hook HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: %d\r\n\r\n" % len(body) + body)
    assert spin(lambda: island.hub.agents.permissions)
    s.close()
    assert spin(lambda: not island.hub.agents.permissions)


def test_ai_without_a_key_says_so(island):
    island.open_module("ask")
    island.hub.ai.ask("hello")
    assert "key in Settings" in island.modules["ask"].answer and not island.hub.ai.busy


def test_shelf_and_clipboard(island, tmp_path, app):
    f = tmp_path / "a.txt"
    f.write_text("hello")
    island.shelve([str(f), str(f)])
    assert island.config.get("shelf_items") == [str(f)]
    clip = island.hub.clipboard
    for i in range(25):
        clip.add({"kind": "text", "text": str(i), "key": str(i)})
    assert len(clip.items) == 20
    island.hub.ask_about_file(str(f))
    island.finish()
    assert "hello" in island.modules["ask"].attachment["text"]


def test_find_overlay_opens_without_ocr(island, spin):
    from ui.find_overlay import Finder
    f = Finder()
    f.open()
    assert spin(lambda: f.bar.count.text() == "Unavailable")
    f.close()
    time.sleep(.01)
