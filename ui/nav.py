"""The tab bar and the launcher."""
from PyQt6.QtCore import QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFontMetricsF
from PyQt6.QtWidgets import QAbstractButton, QGridLayout, QHBoxLayout, QWidget

from i18n import rtl, tr
from styles import theme
from ui import icons
from ui.widgets import (BOLD, LEFT, RIGHT, Button, Card, Elided, Tile, clear_layout, color, font, paint_raised, painter,
                        rounded)


class Tab(QAbstractButton):
    def __init__(self, module, dots):
        super().__init__()
        self.module, self.dots, self.active = module, dots, False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(tr(module.title))
        self.setAccessibleName(tr(module.title))
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)

    def set_active(self, on):
        self.active = on
        self.updateGeometry()
        self.update()

    def sizeHint(self):
        if self.dots:
            return QSize(26 if self.active else 16, 34)
        if not self.active:
            return QSize(36, 34)
        return QSize(int(QFontMetricsF(font(13, BOLD)).horizontalAdvance(tr(self.module.title))) + 50, 34)

    minimumSizeHint = sizeHint

    def enterEvent(self, e):
        self.update()

    def leaveEvent(self, e):
        self.update()

    def paintEvent(self, e):
        t, p = theme(), painter(self)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -3)
        busy, tint = self.module.busy(), self.module.tint()
        if self.dots:
            w = 18 if self.active else 7
            dot = QRectF((self.width() - w) / 2, self.height() / 2 - 3.5, w, 7)
            p.fillPath(rounded(dot, 3.5), QColor(t["text"] if self.active else tint if busy else t["faint"]))
            return
        if self.active:
            paint_raised(p, r, 11, t["card_hi"], t["card_lo"])
        elif self.underMouse() or self.hasFocus():
            p.fillPath(rounded(r, 11), color("#000" if t["light"] else "#fff", .08))
        ink = tint if self.active and not t["light"] else t["text"] if self.active or self.underMouse() else t["muted"]
        x = r.left() + (11 if self.active else (r.width() - 18) / 2)
        if self.active and rtl():
            x = r.right() - 29
        icons.draw(p, self.module.icon, QColor(ink).name(), x, r.center().y() - 9, 18)
        if self.active:
            p.setFont(font(13, BOLD))
            p.setPen(QColor(t["text"]))
            box = QRectF(r.left(), r.top(), r.width() - 37, r.height()) if rtl() else QRectF(x + 26, r.top(), r.width() - 37, r.height())
            p.drawText(box, RIGHT if rtl() else LEFT, QFontMetricsF(p.font()).elidedText(
                tr(self.module.title), Qt.TextElideMode.ElideRight, r.width() - 41))
        elif busy:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(t["success"]))
            p.drawEllipse(QRectF(r.right() - 9, r.top() + 4, 6, 6))


class NavBar(QWidget):
    picked = pyqtSignal(str)
    launcher = pyqtSignal()
    settings = pyqtSignal()
    pin = pyqtSignal(bool)

    def __init__(self, dots=False):
        super().__init__()
        self.dots, self.tabs, self._ids = dots, [], None
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(2)
        self.row = QHBoxLayout()
        self.row.setSpacing(2)
        row.addLayout(self.row)
        row.addStretch()
        self.grid = Button(icon="grid", tip=tr("All modules"), kind="ghost", size=34)
        self.gear = Button(icon="settings", tip=tr("Settings"), kind="ghost", size=34)
        self.keep = Button(icon="pin", tip=tr("Keep open"), kind="ghost", size=34)
        self.grid.setCheckable(True)
        self.keep.setCheckable(True)
        self.grid.clicked.connect(lambda: self.launcher.emit())
        self.gear.clicked.connect(lambda: self.settings.emit())
        self.keep.clicked.connect(self.pin.emit)
        for b in (self.grid, self.gear, self.keep):
            row.addWidget(b)

    def show_tabs(self, modules, current):
        """current: a module id, or None while the launcher is open."""
        ids = [m.id for m in modules]
        if ids != self._ids:
            self._ids = ids
            clear_layout(self.row)
            self.tabs = []
            for m in modules:
                tab = Tab(m, self.dots)
                tab.clicked.connect(lambda _=False, i=m.id: self.picked.emit(i))
                self.row.addWidget(tab)
                self.tabs.append(tab)
        for tab in self.tabs:
            tab.set_active(tab.module.id == current)
        self.grid.setChecked(current is None)


class Launcher(QWidget):
    picked = pyqtSignal(str)
    COLUMNS = 4

    def __init__(self):
        super().__init__()
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(10)
        for i in range(self.COLUMNS):
            self.grid.setColumnStretch(i, 1)
        self.count = 0

    def set_modules(self, modules):
        clear_layout(self.grid)
        items = [(m.id, tr(m.title), m.icon, m.TINT, m.busy()) for m in modules]
        items.append(("find", tr("Find on screen"), "search", "warning", False))
        self.count = len(items)
        for i, (key, title, icon, tint, busy) in enumerate(items):
            card = Card(clickable=True, margins=(6, 10, 6, 8), spacing=1)
            card.setFixedHeight(82)
            card.setAccessibleName(title)
            tile = Tile(icon, 34, theme().get(tint, tint) if tint else None)
            card.box.addWidget(tile, 0, Qt.AlignmentFlag.AlignHCenter)
            name = Elided(title, "strong" if busy else "small")
            name.setAlignment(Qt.AlignmentFlag.AlignCenter)
            card.box.addWidget(name)
            card.clicked.connect(lambda k=key: self.picked.emit(k))
            self.grid.addWidget(card, i // self.COLUMNS, i % self.COLUMNS)

    def content_height(self):
        rows = -(-self.count // self.COLUMNS)
        return rows * 92 - 10
