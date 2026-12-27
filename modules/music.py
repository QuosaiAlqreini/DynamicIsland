from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import QBoxLayout, QHBoxLayout, QStackedLayout, QVBoxLayout, QWidget

from i18n import rtl, tr
from modules.base import Module
from ui.widgets import (LEFT, RIGHT, Button, Elided, Level, Spectrum, Tile, clock, dominant_color, empty_state, label,
                        pixmap_from_bytes)


class MusicModule(Module):
    id, title, icon = "music", "Music", "music"
    HEIGHT = 138

    def __init__(self, hub):
        super().__init__(hub)
        self.art_color = None
        self._art = False
        self.stack = QStackedLayout()
        self.box.addLayout(self.stack)
        self.stack.addWidget(empty_state("music", tr("Nothing playing"), tr(
            "Start something in Spotify, a browser or any other player."), tr("Play"), hub.media.toggle_play_pause))
        page = QWidget()
        self.stack.addWidget(page)
        row = QHBoxLayout(page)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(20)
        self.art = Tile("music", 126, radius=20)
        row.addWidget(self.art, 0, Qt.AlignmentFlag.AlignTop)

        col = QVBoxLayout()
        col.setSpacing(0)
        row.addLayout(col, 1)
        top = QHBoxLayout()
        self.name = Elided(role="title")
        self.spectrum = Spectrum(5)
        top.addWidget(self.name, 1)
        top.addWidget(self.spectrum)
        col.addLayout(top)
        self.artist = Elided(role="muted")
        col.addWidget(self.artist)
        col.addStretch(2)

        ctl = QHBoxLayout()
        ctl.setSpacing(6)
        seek = QHBoxLayout()
        seek.setSpacing(10)
        self.now, self.left = label("0:00", "small"), label("0:00", "small")
        for w in (self.now, self.left):
            w.setFixedWidth(38)
        self.now.setAlignment(LEFT)
        self.left.setAlignment(RIGHT)
        self.bar = Level(interactive=True, name=tr("Position in the track"))
        self.bar.released.connect(hub.media.seek)
        self.bar.moved.connect(lambda f: self.now.setText(clock(f * hub.media.current["duration_sec"])))
        seek.addWidget(self.now)
        seek.addWidget(self.bar, 1)
        seek.addWidget(self.left)
        for line in (seek, ctl):  # like every player, this runs from left to right in Arabic too
            if rtl():
                line.setDirection(QBoxLayout.Direction.RightToLeft)
        col.addLayout(seek)
        col.addStretch(1)

        prev = Button(icon="prev", tip=tr("Previous"), size=38, round_=True, kind="ghost")
        self.play = Button(icon="play", tip=tr("Play or pause"), size=46, round_=True, icon_size=20)
        nxt = Button(icon="next", tip=tr("Next"), size=38, round_=True, kind="ghost")
        prev.clicked.connect(hub.media.previous_track)
        self.play.clicked.connect(hub.media.toggle_play_pause)
        nxt.clicked.connect(hub.media.next_track)
        for b in (prev, self.play, nxt):
            ctl.addWidget(b)
        ctl.addStretch()
        self.mute = Button(icon="volume", tip=tr("Mute"), size=34, kind="ghost", round_=True)
        self.mute.clicked.connect(hub.audio.toggle_mute)
        self.volume = Level(interactive=True, name=tr("Volume"))
        self.volume.setFixedWidth(108)
        self.volume.moved.connect(hub.audio.set_level)
        ctl.addWidget(self.mute)
        ctl.addWidget(self.volume)
        col.addLayout(ctl)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        hub.media.media_updated.connect(self._media)
        hub.audio.volume_changed.connect(self._volume)
        hub.lyrics.changed.connect(self._tick)
        self._media(hub.media.current)
        self._volume(hub.audio.level, hub.audio.muted, False)

    def busy(self):
        return self.hub.media.current["is_playing"]

    def tint(self):
        return self.art_color.name() if self.art_color else super().tint()

    def opened(self):
        self.timer.start(120)

    def closed(self):
        self.timer.stop()

    def _media(self, m):
        self.stack.setCurrentIndex(1 if m["has_media"] else 0)
        if m["art"] is not self._art:
            self._art = m["art"]
            pm = pixmap_from_bytes(m["art"])
            self.art_color = dominant_color(pm)
            self.art.set(pixmap=pm)
            self.hub.media_art, self.hub.media_tint = pm, self.art_color
            self.spectrum.tint = self.bar.tint = self.volume.tint = self.art_color
        self.name.setText(m["title"])
        self.play.set_icon("pause" if m["is_playing"] else "play")
        self._tick()
        self.state_changed.emit()

    def _tick(self):
        m, pos = self.hub.media.current, self.hub.media.position()
        self.spectrum.set_state(m["is_playing"], self.hub.audio.peak() if self.isVisible() else None)
        self.artist.setText(self.hub.lyrics.line(pos) or "  ·  ".join(x for x in (m["artist"], m["source"]) if x))
        dur = m["duration_sec"]
        if not self.bar.dragging:
            self.bar.set_value(pos / dur if dur else 0)
            self.now.setText(clock(pos))
        self.left.setText(f"-{clock(dur - pos)}" if dur else "")

    def _volume(self, level, muted, _external):
        self.mute.set_icon("mute" if muted or level < .005 else "volume")
        self.volume.set_value(0 if muted else level)
        self.volume.setEnabled(self.hub.audio.available)
