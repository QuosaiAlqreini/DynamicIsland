"""Live activities: things in progress, from the local API or from the island itself."""
import re
import time
import uuid

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

_COLOR = re.compile(r"#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})")


def _text(value, limit):
    return value.strip()[:limit] if isinstance(value, str) else ""


def _number(value):
    ok = isinstance(value, (int, float)) and not isinstance(value, bool) and value == value
    return float(value) if ok else None


def parse(payload):
    """Validate a request body. Returns a clean activity, or raises ValueError."""
    if not isinstance(payload, dict):
        raise ValueError("send a JSON object")
    title, progress = _text(payload.get("title"), 120), _number(payload.get("progress"))
    if not title and progress is None:
        raise ValueError("send a title or a progress")
    color, action = payload.get("color"), payload.get("action")
    duration, priority = _number(payload.get("duration")), _number(payload.get("priority"))
    return {
        "id": _text(payload.get("id"), 64) or uuid.uuid4().hex[:12],
        "title": title,
        "subtitle": _text(payload.get("subtitle"), 300),
        "icon": _text(payload.get("icon"), 20) or "bell",
        "color": color if isinstance(color, str) and _COLOR.fullmatch(color) else None,
        "progress": None if progress is None else max(0.0, min(1.0, progress)),
        "duration": None if duration is None else max(.5, min(86400.0, duration)),
        "priority": 50 if priority is None else int(max(0, min(99, priority))),
        "action": action if isinstance(action, str) and re.match(r"https?://", action) else None,
        "expand": payload.get("expand") if isinstance(payload.get("expand"), bool) else None,
        "source": _text(payload.get("source"), 40) or "api",
    }


class ActivityStore(QObject):
    changed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.items = {}
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._expire)

    def upsert(self, activity):
        now = time.time()
        old = self.items.get(activity["id"])
        activity["started"] = old["started"] if old else now
        activity["until"] = now + activity["duration"] if activity["duration"] else None
        self.items[activity["id"]] = activity
        if activity["until"] and not self.timer.isActive():
            self.timer.start(250)
        self.changed.emit()

    def remove(self, key):
        if self.items.pop(key, None) is None:
            return False
        self.changed.emit()
        return True

    def _expire(self):
        now = time.time()
        gone = [k for k, a in self.items.items() if a["until"] and a["until"] <= now]
        for k in gone:
            del self.items[k]
        if not any(a["until"] for a in self.items.values()):
            self.timer.stop()
        if gone:
            self.changed.emit()

    def ordered(self):
        return sorted(self.items.values(), key=lambda a: (-a["priority"], -a["started"]))
