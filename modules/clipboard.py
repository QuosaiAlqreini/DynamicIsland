import time
from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import QMimeData, QStandardPaths
from PyQt6.QtWidgets import QApplication, QHBoxLayout, QVBoxLayout

from i18n import tr
from modules.base import Module
from modules.shelf import PICTURES, file_mime, file_picture, start_drag
from services.clipboard_service import describe
from ui.widgets import Button, Card, Elided, Scroll, Tile, ago, empty_state, label


class Row(Card):
    def __init__(self, module, item):
        super().__init__(horizontal=True, spacing=12, margins=(11, 7, 10, 7), clickable=True, radius=14)
        self.module, self.item, self.press = module, item, None
        self.setFixedHeight(56)
        self.setToolTip(tr("Click to copy again. Drag it into another app."))
        tile = Tile({"text": "clipboard", "image": "camera", "files": "file"}[item["kind"]], 36)
        self.pm = item.get("pixmap")
        if item["kind"] == "files" and item["files"][0].lower().endswith(PICTURES):
            self.pm = file_picture(item["files"][0])
        if self.pm:
            tile.set(pixmap=self.pm)
        self.box.addWidget(tile)
        col = QVBoxLayout()
        col.setSpacing(0)
        col.addWidget(Elided(describe(item), "strong"))
        col.addWidget(label(ago(time.time() - item["time"]), "small"))
        self.box.addLayout(col, 1)
        actions = [("chat", tr("Ask AI about it"), lambda: module.hub.ask_about_clip(item)),
                   ("close", tr("Forget it"), lambda: module.service.remove(item))]
        if item["kind"] != "text":
            actions.insert(1, ("folder", tr("Keep on the shelf"), lambda: module.shelve(item)))
        for icon, tip, fn in actions:
            b = Button(icon=icon, tip=tip, kind="ghost", size=30, icon_size=15)
            b.clicked.connect(fn)
            self.box.addWidget(b)

    def mousePressEvent(self, e):
        self.press = e.position()

    def mouseMoveEvent(self, e):
        if not self.press or (e.position() - self.press).manhattanLength() < QApplication.startDragDistance():
            return
        self.press = None
        if self.item["kind"] == "files":
            mime = file_mime(self.item["files"])
        else:
            mime = QMimeData()
            if self.item["kind"] == "text":
                mime.setText(self.item["text"])
            else:
                mime.setImageData(self.item["pixmap"].toImage())
        start_drag(self, mime, self.pm)

    def mouseReleaseEvent(self, e):
        if self.press:  # a drag clears it
            self.press = None
            self.module.copy(self.item)


class ClipboardModule(Module):
    id, title, icon = "clipboard", "Clipboard", "clipboard"

    def __init__(self, hub):
        super().__init__(hub)
        self.service = hub.clipboard
        head = QHBoxLayout()
        self.note = label("", "small")
        clear = Button(tr("Clear"), kind="ghost")
        clear.clicked.connect(self.service.clear)
        head.addWidget(self.note)
        head.addStretch()
        head.addWidget(clear)
        self.box.addLayout(head)
        self.list = Scroll(spacing=6)
        self.box.addWidget(self.list, 1)
        self.service.changed.connect(self.refresh)
        self.refresh()

    def content_height(self):
        n = len(self.service.items)
        return min(290, 46 + n * 62) if n else 190

    def opened(self):
        self.refresh()

    def copy(self, item):
        self.service.copy(item)
        self.note.setText(tr("Copied"))

    def shelve(self, item):
        if item["kind"] == "files":
            paths = item["files"]
        else:
            root = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.PicturesLocation)
            folder = Path(root) / "Screenshots"
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / f"Island {datetime.now():%Y-%m-%d %H%M%S}.png"
            if not item["pixmap"].save(str(path)):
                self.note.setText(tr("Could not save the picture in {folder}", folder=folder))
                return
            paths = [str(path)]
        self.hub.shelve(paths)

    def refresh(self):
        self.list.clear()
        items = self.service.items
        self.note.setText(tr("Click to copy again. Kept in memory only.") if items else "")
        for i in items:
            self.list.box.addWidget(Row(self, i))
        if items:
            self.list.box.addStretch()
        else:
            on = self.config.get("clipboard_enabled")
            self.list.box.addWidget(empty_state("clipboard", tr("Nothing copied yet") if on else tr("Clipboard history is off"),
                                                tr(
                "The last 20 things you copy are kept here until you close the island. Password managers are skipped.") if on else tr("Turn it on in Settings.")))
        self.height_changed.emit()
