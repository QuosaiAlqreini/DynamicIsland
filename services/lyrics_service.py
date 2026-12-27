"""Synced lyrics from lrclib.net. Off by default: it sends the title and artist you play."""
import bisect
import re

import requests
from PyQt6.QtCore import QObject, pyqtSignal

from config import ConfigManager
from services import tasks

_TAG = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\]")


def parse_lrc(text):
    """LRC text to a sorted list of (seconds, line). One line can carry several times."""
    out = []
    for line in (text or "").splitlines():
        words = _TAG.sub("", line).strip()
        out += [(int(m) * 60 + float(s), words) for m, s in _TAG.findall(line)]
    return sorted(out)


def line_at(lines, seconds):
    i = bisect.bisect_right([t for t, _ in lines], seconds) - 1
    return lines[i][1] if i >= 0 else ""


class LyricsService(QObject):
    changed = pyqtSignal()

    def __init__(self, media):
        super().__init__()
        self.config, self.key, self.lines = ConfigManager(), None, []
        media.media_updated.connect(self._on_media)

    def _on_media(self, m):
        key = (m["title"], m["artist"], round(m["duration_sec"])) if m["has_media"] else None
        if not self.config.get("lyrics_enabled"):
            key = None
        if key == self.key:
            return
        self.key, self.lines = key, []
        self.changed.emit()
        if key and m["artist"]:
            tasks.run(lambda: self._fetch(m), lambda lines: self._loaded(key, lines), lambda e: None)

    @staticmethod
    def _fetch(m):
        params = {"track_name": m["title"], "artist_name": m["artist"]}
        if m["duration_sec"]:
            params["duration"] = round(m["duration_sec"])
        r = requests.get("https://lrclib.net/api/get", params=params, timeout=10)
        return parse_lrc(r.json().get("syncedLyrics")) if r.ok else []

    def _loaded(self, key, lines):
        if key == self.key:
            self.lines = lines
            self.changed.emit()

    def line(self, seconds):
        return line_at(self.lines, seconds + .2) if self.lines else ""
