"""Draw every panel with sample data, to look at the design without running the app.

    python tools/preview.py out [theme] [language]
"""
import os
import sys
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path

if sys.platform != "win32":
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["QT_SCALE_FACTOR"] = "2"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config  # noqa: E402
import i18n  # noqa: E402

# Sample data must not touch the real settings.
config.CONFIG_DIR = Path(tempfile.mkdtemp())
config.CONFIG_FILE = config.CONFIG_DIR / "config.json"

from PyQt6.QtCore import QBuffer, QIODevice, QRect, QRectF  # noqa: E402
from PyQt6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPixmap  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from hub import Hub  # noqa: E402
from island_window import CANVAS_H, CANVAS_W, DynamicIslandWindow  # noqa: E402
from services import tasks  # noqa: E402
from services.activities import parse  # noqa: E402
from services.local_api import PermissionRequest  # noqa: E402
from ui.settings_window import SettingsWindow  # noqa: E402


def artwork():
    img = QImage(300, 300, QImage.Format.Format_RGB32)
    p = QPainter(img)
    g = QLinearGradient(0, 0, 300, 300)
    for at, c in ((0, "#2b1d5c"), (.5, "#b2456e"), (1, "#f0a25a")):
        g.setColorAt(at, QColor(c))
    p.fillRect(img.rect(), g)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QColor(0, 0, 0, 0))
    p.setBrush(QColor("#ffd9a0"))
    p.drawEllipse(QRectF(150, 70, 90, 90))
    p.setBrush(QColor("#2a1746"))
    p.drawEllipse(QRectF(-80, 190, 330, 260))
    p.setBrush(QColor("#1b0f33"))
    p.drawEllipse(QRectF(120, 220, 330, 260))
    p.end()
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    return bytes(buf.data())


def fill(hub, folder):
    now = time.time()
    hub.media.publish({"title": "Midnight City", "artist": "M83", "album": "", "is_playing": True, "has_media": True,
                       "source": "Spotify", "position_sec": 97, "duration_sec": 244, "at": now, "art": artwork()})
    hub.audio.available, hub.audio.level = True, .62
    hub.audio.volume_changed.emit(.62, False, False)
    import math
    for i in range(60):
        hub.system.publish({"cpu_percent": 34 + 18 * math.sin(i / 5) + 9 * math.sin(i * 1.7), "mem_percent": 61 + i / 12,
                            "mem_used_gb": 20.9, "mem_total_gb": 32, "gpu_percent": 16 + 9 * math.sin(i / 8 + 2),
                            "net_down": 1.9e6, "net_up": 2.1e5, "battery_percent": 78, "battery_plugged": False,
                            "uptime": "5h 12m"})
    hub.config.set("weather_place", {"name": "Lisbon", "region": "Portugal", "lat": 0, "lon": 0})
    hour = datetime.now().replace(minute=0)
    codes = [2, 2, 3, 61, 63, 80, 3, 1, 0, 0, 0, 0]
    hub.bluetooth.available = True
    hub.bluetooth.publish([
        {"id": "A", "name": "WH-1000XM5", "kind": "headphones", "battery": 80},
        {"id": "B", "name": "MX Master 3S", "kind": "mouse", "battery": 45},
        {"id": "C", "name": "Xbox Wireless Controller", "kind": "gamepad", "battery": 15},
        {"id": "D", "name": "Keychron K2", "kind": "keyboard", "battery": None}])
    hub.weather.publish({
        "temp": 21, "feels": 20, "code": 2, "day": True,
        "hours": [{"time": (hour + timedelta(hours=i)).isoformat(), "temp": 21 - i * .6, "rain": [0, 5, 15, 45, 70, 55][i % 6],
                   "code": codes[i], "day": True} for i in range(12)],
        "days": [{"date": (hour + timedelta(days=i)).date().isoformat(), "max": 22 - i % 3, "min": 13 + i % 2,
                  "rain": [10, 0, 65, 40, 0, 0, 20][i], "code": [2, 0, 63, 80, 1, 0, 3][i]} for i in range(7)]})
    t = datetime.now().astimezone()
    hub.config.set("calendar_urls", ["https://example.com/a.ics"])
    hub.calendar.events = [{"title": "Design review", "start": t + timedelta(minutes=24), "end": t + timedelta(minutes=54),
                            "all_day": False, "location": "", "call": "https://meet.google.com/abc"}]
    hub.calendar.changed.emit()
    today = datetime.now()
    days = [((today - timedelta(days=6 - i)).date(), n) for i, n in enumerate(
        (3.1e6, 5.4e6, 1.2e6, 0, 6.8e6, 4.4e6, 4.8e6))]
    use = {"today": 4.8e6, "responses": 141, "input": 1e5, "output": 93e3, "cache_read": 4e6, "cache_write": 3e5,
           "last_5h": 2.3e6, "days": days}
    base = {"kind": "claude", "model": "", "reply": "", "cwd": "C:/code/api-server"}
    hub.agents.apply({"limits": {}, "usage": {"claude": use, "codex": use}, "sessions": [
        {**base, "id": "a", "project": "api-server", "prompt": "", "action": "Running npm test", "state": "working",
         "since": now - 91, "last": now},
        {**base, "id": "b", "project": "DynamicIsland", "prompt": "", "action": "Editing styles.py", "state": "working",
         "since": now - 317, "last": now},
        {**base, "id": "c", "project": "landing-page", "prompt": "Make the hero section responsive", "action": "",
         "state": "done", "since": now, "last": now - 640}]})
    hub.config.set("github_repos", ["QuosaiAlqreini/DynamicIsland", "python/cpython"])
    row = {"id": 1, "title": "Add quiet hours", "ref": "#12", "url": "", "who": "", "at": ""}
    hub.github.data = {r: {"pulls": [row] * n, "issues": [], "commits": [], "releases": []} for r, n in zip(
        hub.config.get("github_repos"), (2, 30))}
    hub.github.updated = now
    hub.github.changed.emit()
    files = [folder / "report.pdf", folder / "cover.png", folder / "notes.md"]
    for f in files:
        f.write_bytes(artwork() if f.suffix == ".png" else b"x")
    hub.config.set("shelf_items", [str(f) for f in files])
    pm = QPixmap()
    pm.loadFromData(artwork())
    for item in ({"kind": "files", "files": [str(files[0])], "key": 1}, {"kind": "image", "pixmap": pm, "key": 2},
                 {"kind": "text", "text": "SELECT id, name FROM users WHERE active = 1", "key": 3}):
        hub.clipboard.add(item)
    hub.hydration.drink(5)
    hub.config.set("hydration_enabled", True)
    hub.hydration.changed.emit()
    hub.alerts.push("New pull request in DynamicIsland", "#12 Add quiet hours", "github", None, "github")
    hub.alerts.push("Deploy finished", "api v2.3 is live", "check", "success", "activities")


def main():
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "preview")
    out.mkdir(parents=True, exist_ok=True)
    app = QApplication([])
    i18n.load(sys.argv[3] if len(sys.argv) > 3 else "en")
    app.setLayoutDirection(i18n.direction())
    tasks.init()
    hub = Hub()
    hub.agents.scan = lambda: None
    if len(sys.argv) > 2:
        hub.config.set("theme", sys.argv[2])
    island = DynamicIslandWindow(hub)
    island.poll.stop()
    island.show()
    fill(hub, config.CONFIG_DIR)

    def shot(name):
        island.finish()
        for _ in range(3):
            app.processEvents()
        island.finish()
        r = island.island_rect()
        h = int(r.height() + 56)
        pm = QPixmap(CANVAS_W * 2, h * 2)
        pm.setDevicePixelRatio(2)
        p = QPainter(pm)
        g = QLinearGradient(0, 0, CANVAS_W, h)
        for at, c in ((0, "#7f9db8"), (.55, "#b9b7c9"), (1, "#d9b9a4")):
            g.setColorAt(at, QColor(c))
        p.fillRect(QRect(0, 0, CANVAS_W, h), g)
        p.drawPixmap(0, 0, island.grab(QRect(0, 0, CANVAS_W, min(h, CANVAS_H))))
        p.end()
        pm.save(str(out / f"{name}.png"))

    shot("compact-alert")
    island._alert_over()
    shot("compact-agent")
    hub.agents.apply({"limits": {}, "usage": hub.agents.usage, "sessions": [
        {**s, "state": "done"} for s in hub.agents.sessions]})
    island._alert_over()
    shot("compact-music")
    hub.media.publish({**hub.media.current, "is_playing": False})
    hub.alerts.mark_read()
    shot("compact-clock")
    hub.media.publish({**hub.media.current, "is_playing": True})
    for s in hub.agents.sessions[:2]:
        s["state"] = "working"
    hub.agents.changed.emit()
    hub.activities.upsert(parse({"id": "b", "title": "Building api-server", "subtitle": "Step 4 of 9", "icon": "code",
                                 "progress": .42}))
    hub.activities.upsert(parse({"id": "d", "title": "Downloading model", "subtitle": "3.1 of 4.7 GB", "icon": "download",
                                 "progress": .66, "color": "#5fd394"}))
    shot("compact-activity")
    island.expand("music")
    island.modules["music"].spectrum.shown = .7
    for key in island.modules:
        island.switch(key)
        shot(key)
    hub.ai.started.emit("Why does my build fail on Windows?")
    hub.ai.finished.emit("Claude Code", "The path is too long. Windows stops at **260 characters** unless long paths are "
                         "on.\n\n1. Open the registry editor\n2. Set `LongPathsEnabled` to `1`\n3. Restart the terminal")
    island.switch("ask")
    shot("ask-answer")
    hub.agents.permissions.append(PermissionRequest({
        "cwd": "C:/code/api-server", "tool_name": "Bash", "tool_input": {"command": "npm run migrate -- --env staging"},
        "permission_suggestions": [{}]}))
    hub.agents.changed.emit()
    island.switch("agents")
    shot("agents-permission")
    island.switch(None)
    shot("launcher")
    for page, _, _ in SettingsWindow.PAGES:
        w = SettingsWindow(hub, page)
        w.show()
        app.processEvents()
        w.grab().save(str(out / f"settings-{page}.png"))
        w.close()


if __name__ == "__main__":
    main()
