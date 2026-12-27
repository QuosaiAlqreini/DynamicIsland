"""A timer that reminds you to drink water and counts today's glasses."""
import time
from datetime import date

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from config import ConfigManager
from i18n import tr


class HydrationService(QObject):
    changed = pyqtSignal()

    def __init__(self, alerts):
        super().__init__()
        self.alerts, self.config = alerts, ConfigManager()
        self.due = time.time() + self._interval()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)

    def _interval(self):
        return max(5, int(self.config.get("hydration_interval_min"))) * 60

    def start(self):
        self.timer.start(1000)

    @property
    def enabled(self):
        return bool(self.config.get("hydration_enabled"))

    @property
    def count(self):
        return self.config.get("hydration_count") if self.config.get("hydration_date") == str(date.today()) else 0

    def set_enabled(self, on):
        self.config.set("hydration_enabled", on)
        self.restart()

    def restart(self):
        self.due = time.time() + self._interval()
        self.changed.emit()

    def drink(self, n=1):
        count = max(0, self.count + n)
        self.config.set("hydration_date", str(date.today()))
        self.config.set("hydration_count", count)
        if n > 0:
            self.due = time.time() + self._interval()
        self.changed.emit()

    def left(self):
        return max(0, self.due - time.time())

    def _tick(self):
        if self.enabled and time.time() >= self.due:
            self.due = time.time() + self._interval()
            goal = self.config.get("hydration_goal")
            if self.count < goal:
                self.alerts.push(tr("Time for a glass of water"), tr("{n} of {goal} today", n=self.count, goal=goal), "drop", "#55aefc",
                                 "hydration", duration=8)
        self.changed.emit()
