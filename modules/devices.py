from PyQt6.QtWidgets import QGridLayout, QHBoxLayout, QVBoxLayout

from i18n import tr
from modules.base import Module
from services import windows_shell
from styles import theme
from ui.widgets import Button, Card, Elided, Level, Scroll, Tile, empty_state, label


def battery_color(level):
    return theme()["danger" if level <= 20 else "success"]


class DevicesModule(Module):
    id, title, icon = "devices", "Bluetooth", "bluetooth"
    TINT = "#5b9bff"

    def __init__(self, hub):
        super().__init__(hub)
        self.service = hub.bluetooth
        head = QHBoxLayout()
        self.count = label("", "small")
        more = Button(tr("Bluetooth settings"), kind="ghost")
        more.clicked.connect(lambda: windows_shell.launch("ms-settings:bluetooth"))
        head.addWidget(self.count)
        head.addStretch()
        head.addWidget(more)
        self.box.addLayout(head)
        self.list = Scroll(spacing=8)
        self.box.addWidget(self.list, 1)
        self.service.changed.connect(self.refresh)
        self.refresh()

    def busy(self):
        d = self.service.lowest()
        return bool(d) and d["battery"] <= 20

    def content_height(self):
        n = (len(self.service.devices) + 1) // 2
        return min(300, 44 + n * 72) if n else 190

    def opened(self):
        self.service.refresh()

    def refresh(self):
        devices = self.service.devices
        self.count.setText(tr("{n} connected", n=len(devices)) if devices else "")
        self.list.clear()
        if devices:
            grid = QGridLayout()
            grid.setSpacing(8)
            # The one to charge first comes first. Those without a battery level come last.
            for i, d in enumerate(sorted(devices, key=lambda d: 101 if d["battery"] is None else d["battery"])):
                grid.addWidget(self._card(d), i // 2, i % 2, 1, 1 if len(devices) > 1 else 2)
            grid.setColumnStretch(0, 1)
            grid.setColumnStretch(1, 1)
            self.list.box.addLayout(grid)
            self.list.box.addStretch()
        elif self.service.available:
            self.list.box.addWidget(empty_state("bluetooth", tr("Nothing connected"), tr(
                "Headphones, mice, keyboards and controllers show up here with their battery.")))
        else:
            self.list.box.addWidget(empty_state("bluetooth", tr("Bluetooth is not available"), tr(
                "This needs Windows 10 or 11 and the winsdk package.")))
        self.height_changed.emit()
        self.state_changed.emit()

    def _card(self, d):
        level = d["battery"]
        card = Card(horizontal=True, spacing=12, margins=(12, 9, 16, 9))
        card.setFixedHeight(64)
        card.box.addWidget(Tile(d["kind"], 38, self.TINT))
        col = QVBoxLayout()
        col.setSpacing(4)
        top = QHBoxLayout()
        top.addWidget(Elided(d["name"], "strong"), 1)
        if level is not None:
            top.addWidget(label(f"{level}%", "strong"))
        col.addLayout(top)
        if level is None:
            col.addWidget(Elided(tr("Does not tell Windows its battery level"), "small"))
        else:
            col.addWidget(Level(level / 100, tint=battery_color(level), thickness=8))
        card.box.addLayout(col, 1)
        return card
