import os

from PyQt6.QtCore import QFileInfo, QMimeData, QPoint, QRectF, Qt, QUrl
from PyQt6.QtGui import QDrag, QImageReader, QPixmap
from PyQt6.QtWidgets import QApplication, QFileIconProvider, QHBoxLayout, QScrollArea, QVBoxLayout, QWidget

from i18n import tr
from modules.base import Module
from services import windows_shell
from styles import theme
from ui.widgets import Button, Elided, Tile, clear_layout, empty_state, label, paint_raised, painter

PICTURES = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp")


def file_picture(path, size=128):
    """A thumbnail for pictures, otherwise the icon Windows gives the file."""
    if path.lower().endswith(PICTURES):
        reader = QImageReader(path)
        s = reader.size()
        if s.isValid():
            reader.setScaledSize(s.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatioByExpanding))
            pm = QPixmap.fromImage(reader.read())
            if not pm.isNull():
                return pm
    return QFileIconProvider().icon(QFileInfo(path)).pixmap(64, 64)


def start_drag(widget, mime, pixmap=None):
    drag = QDrag(widget)
    drag.setMimeData(mime)
    if pixmap and not pixmap.isNull():
        drag.setPixmap(pixmap.scaled(64, 64, Qt.AspectRatioMode.KeepAspectRatio,
                                     Qt.TransformationMode.SmoothTransformation))
        drag.setHotSpot(QPoint(16, 16))
    drag.exec(Qt.DropAction.CopyAction | Qt.DropAction.LinkAction, Qt.DropAction.CopyAction)


def file_mime(paths):
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(p) for p in paths])
    return mime


class Item(QWidget):
    def __init__(self, module, path):
        super().__init__()
        self.module, self.path, self.press = module, path, None
        self.setFixedSize(108, 118)
        self.setToolTip(path)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.pm = file_picture(path)
        box = QVBoxLayout(self)
        box.setContentsMargins(8, 14, 8, 10)
        box.setSpacing(4)
        tile = Tile("folder" if os.path.isdir(path) else "file", 56)
        if path.lower().endswith(PICTURES):
            tile.set(pixmap=self.pm)
        box.addWidget(tile, 0, Qt.AlignmentFlag.AlignHCenter)
        name = Elided(os.path.basename(path.rstrip("/\\")), "small")
        name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        box.addWidget(name)
        self.buttons = []
        for icon, tip, x, fn in (("chat", tr("Ask AI about it"), 5, lambda: module.ask(path)),
                                 ("close", tr("Take it off the shelf"), 77, lambda: module.remove(path))):
            b = Button(icon=icon, tip=tip, size=27, icon_size=13, round_=True)
            b.setParent(self)
            b.move(x, 4)
            b.clicked.connect(fn)
            b.hide()
            self.buttons.append(b)

    def enterEvent(self, e):
        for b in self.buttons:
            b.show()
        self.update()

    def leaveEvent(self, e):
        for b in self.buttons:
            b.hide()
        self.update()

    def mousePressEvent(self, e):
        self.press = e.position()

    def mouseMoveEvent(self, e):
        if self.press and (e.position() - self.press).manhattanLength() > QApplication.startDragDistance():
            self.press = None
            start_drag(self, file_mime([self.path]), self.pm)

    def mouseDoubleClickEvent(self, e):
        windows_shell.open_path(self.path)

    def paintEvent(self, e):
        if self.underMouse():
            t = theme()
            paint_raised(painter(self), QRectF(self.rect()).adjusted(1, 1, -1, -4), 16, t["card_hi"], t["card_lo"])


class ShelfModule(Module):
    id, title, icon = "shelf", "Shelf", "folder"
    HEIGHT = 158

    def __init__(self, hub):
        super().__init__(hub)
        self.head = QWidget()
        head = QHBoxLayout(self.head)
        head.setContentsMargins(0, 0, 0, 0)
        clear = Button(tr("Clear"), kind="ghost")
        clear.clicked.connect(lambda: self._save([]))
        head.addWidget(label(tr("Drag files out to use them. Double-click opens one."), "small"))
        head.addStretch()
        head.addWidget(clear)
        self.box.addWidget(self.head)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.wheelEvent = self._wheel
        body = QWidget()
        self.row = QHBoxLayout(body)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.scroll.setWidget(body)
        self.box.addWidget(self.scroll, 1)
        self.refresh()

    def _wheel(self, e):
        bar = self.scroll.horizontalScrollBar()
        bar.setValue(bar.value() - e.angleDelta().y())
        e.accept() if bar.maximum() else e.ignore()

    def items(self):
        return self.config.get("shelf_items")

    def opened(self):
        self.refresh()

    def _save(self, items):
        self.config.set("shelf_items", items)
        self.refresh()

    def add(self, paths):
        self._save(self.items() + [p for p in dict.fromkeys(paths) if p not in self.items()])

    def remove(self, path):
        self._save([p for p in self.items() if p != path])

    def ask(self, path):
        self.hub.ask_about_file(path)

    def refresh(self):
        clear_layout(self.row)
        found = [p for p in self.items() if os.path.exists(p)]
        self.head.setVisible(bool(found))
        for p in found:
            self.row.addWidget(Item(self, p))
        if found:
            self.row.addStretch()
        else:
            self.row.addWidget(empty_state("folder", tr("Drop files on the island"), tr(
                "It holds them until you drag them into another app. The files stay where they are.")))
        self.state_changed.emit()
