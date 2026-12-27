"""The search bar and the highlights of Find on screen, one window per monitor."""
from PyQt6.QtCore import QObject, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QCursor, QGuiApplication, QPen
from PyQt6.QtWidgets import QHBoxLayout, QWidget

from i18n import tr
from services import tasks
from services.find_service import find_matches, read_image
from styles import stylesheet, theme
from ui.surface import paint_body, paint_rim, paint_shadow
from ui.widgets import Button, Field, color, label, painter, rounded

FLAGS = Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool


class Highlights(QWidget):
    def __init__(self, screen):
        super().__init__(None, FLAGS | Qt.WindowType.WindowTransparentForInput | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setGeometry(screen.geometry())
        self.boxes, self.current = [], None

    def paintEvent(self, e):
        if not self.boxes:
            return
        p = painter(self)
        p.fillRect(self.rect(), color("#000", .30))
        for b in self.boxes:
            on = b is self.current
            path = rounded(b.adjusted(-5, -4, 5, 4), 6)
            p.fillPath(path, color("#ff9f2e" if on else "#ffe066", .42 if on else .28))
            p.setPen(QPen(QColor("#ff9f2e" if on else "#ffe066"), 2.4 if on else 1.4))
            p.drawPath(path)


class Bar(QWidget):
    def __init__(self, finder):
        super().__init__(None, FLAGS)
        self.finder = finder
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet(stylesheet())
        self.setFixedSize(560, 116)
        row = QHBoxLayout(self)
        row.setContentsMargins(44, 26, 40, 42)
        row.setSpacing(6)
        self.field = Field(tr("Find on screen"), "search")
        self.field.edit.textChanged.connect(finder.search)
        self.count = label("", "small")
        row.addWidget(self.field, 1)
        row.addWidget(self.count)
        for icon, tip, fn in (("left", tr("Previous (Shift+Enter)"), lambda: finder.step(-1)),
                              ("right", tr("Next (Enter)"), lambda: finder.step(1)),
                              ("sync", tr("Read the screen again"), finder.read), ("close", tr("Close (Esc)"), finder.close)):
            b = Button(icon=icon, tip=tip, kind="ghost", size=32, icon_size=15)
            b.clicked.connect(lambda _=False, f=fn: f())
            row.addWidget(b)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.finder.close()
        elif e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.finder.step(-1 if e.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1)

    def paintEvent(self, e):
        p, r = painter(self), QRectF(30, 14, self.width() - 60, self.height() - 44)
        paint_shadow(p, r, 24)
        paint_body(p, rounded(r, 24), r, theme()["warning"], .5)
        paint_rim(p, rounded(r, 24), r)


class Finder(QObject):
    def __init__(self):
        super().__init__()
        self.bar, self.layers, self.lines = None, [], {}
        self.matches, self.index, self.job = [], -1, 0

    def toggle(self):
        self.close() if self.bar else self.open()

    def open(self):
        if self.bar:
            return self.bar.activateWindow()
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        self.bar = Bar(self)
        g = screen.availableGeometry()
        self.bar.move(g.center().x() - self.bar.width() // 2, g.top() + 64)
        self.read()

    def read(self):
        """Take the picture with our own windows out of the way, then recognise it on a thread."""
        self.job += 1
        job = self.job
        self._drop_layers()
        self.bar.hide()
        self.lines, self.matches, self.index = {}, [], -1
        QTimer.singleShot(180, lambda: self._capture(job))

    def _capture(self, job):
        if job != self.job or not self.bar:
            return
        screens = QGuiApplication.screens()
        shots = [(s, s.grabWindow(0).toImage()) for s in screens]
        self.layers = [(s, Highlights(s)) for s in screens]
        for _, w in self.layers:
            w.show()
        self.bar.show()
        self.bar.activateWindow()
        self.bar.field.edit.setFocus()
        self.bar.count.setText(tr("Reading…"))
        for screen, img in shots:
            scale = img.width() / max(1, screen.geometry().width())
            tasks.run(lambda i=img: read_image(i), lambda lines, s=screen, k=scale: self._read(job, s, k, lines),
                      lambda e: self._failed(job, e))

    def _read(self, job, screen, scale, lines):
        if job == self.job and self.bar:
            self.lines[screen] = [[(w, QRectF(r.x() / scale, r.y() / scale, r.width() / scale, r.height() / scale))
                                   for w, r in line] for line in lines]
            self.search(self.bar.field.text())

    def _failed(self, job, e):
        if job == self.job and self.bar:
            self.bar.count.setText(tr("Unavailable"))
            self.bar.count.setToolTip(str(e))
            self.bar.field.edit.setPlaceholderText(str(e))

    def search(self, text):
        self.matches, self.index = [], -1
        for screen, layer in self.layers:
            layer.boxes = find_matches(self.lines.get(screen, []), text)
            layer.current = None
            self.matches += [(layer, b) for b in layer.boxes]
            layer.update()
        self._count(text)

    def _count(self, text=""):
        if not self.lines:
            return
        n = len(self.matches)
        self.bar.count.setText(tr("{i} of {n}", i=self.index + 1, n=n) if self.index >= 0 else tr("{n} found", n=n) if text.strip() else "")

    def step(self, n):
        if not self.matches:
            return
        self.index = (self.index + n) % len(self.matches) if self.index >= 0 else (0 if n > 0 else len(self.matches) - 1)
        layer, box = self.matches[self.index]
        for _, w in self.layers:
            w.current = box if w is layer else None
            w.update()
        QCursor.setPos(layer.mapToGlobal(box.center().toPoint()))
        self._count(self.bar.field.text())

    def _drop_layers(self):
        for _, w in self.layers:
            w.close()
            w.deleteLater()
        self.layers = []

    def close(self):
        self.job += 1
        self._drop_layers()
        self.lines, self.matches = {}, []
        if self.bar:
            self.bar.close()
            self.bar.deleteLater()
            self.bar = None
