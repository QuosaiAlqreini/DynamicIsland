"""Short alerts, their history, and the hours when they stay quiet."""
import time
from datetime import datetime, timedelta

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from config import ConfigManager


def _minutes(text):
    h, m = str(text).split(":")
    return int(h) * 60 + int(m)


def in_quiet_hours(now, start, end, days):
    """days: weekdays (Monday is 0) on which the period starts. It may run past midnight."""
    try:
        a, b = _minutes(start), _minutes(end)
    except ValueError:
        return False
    cur = now.hour * 60 + now.minute
    if a == b:
        return now.weekday() in days
    if a < b:
        return a <= cur < b and now.weekday() in days
    if cur >= a:
        return now.weekday() in days
    return cur < b and (now - timedelta(days=1)).weekday() in days


class AlertCenter(QObject):
    show = pyqtSignal(dict)
    changed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.config = ConfigManager()
        self.history = []
        self.unread = 0
        self.waiting = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._release)
        self.timer.start(15000)

    def is_quiet(self):
        c = self.config
        if c.get("focus_mode"):
            return True
        return bool(c.get("quiet_enabled")) and in_quiet_hours(
            datetime.now(), c.get("quiet_start"), c.get("quiet_end"), c.get("quiet_days"))

    def set_focus_mode(self, on):
        self.config.set("focus_mode", on)
        self.changed.emit()
        self._release()

    def push(self, title, subtitle="", icon="bell", color=None, module=None, action=None, duration=5.0,
             permission=False, keep=True, expand=False):
        alert = {"title": title, "subtitle": subtitle, "icon": icon, "color": color, "module": module,
                 "action": action, "duration": duration, "time": time.time(), "expand": expand}
        if keep:
            self.history.insert(0, alert)
            del self.history[60:]
            self.unread += 1
            self.changed.emit()
        if self.is_quiet() and not (permission and self.config.get("quiet_allow_permissions")):
            self.waiting = alert if keep else self.waiting
        else:
            self.show.emit(alert)

    def _release(self):
        if self.waiting and not self.is_quiet():
            alert, self.waiting = self.waiting, None
            self.show.emit(alert)

    def mark_read(self):
        if self.unread:
            self.unread = 0
            self.changed.emit()

    def clear(self):
        self.history.clear()
        self.unread = 0
        self.changed.emit()
