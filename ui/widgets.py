"""Building blocks with depth: raised cards and buttons, sunken wells and tracks."""
import math

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (QColor, QFont, QFontMetricsF, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap)
from PyQt6.QtWidgets import (QAbstractButton, QComboBox, QHBoxLayout, QLabel, QLineEdit, QScrollArea, QSizePolicy, QVBoxLayout,
                             QWidget)

from i18n import rtl, tr
from styles import FONT_FAMILIES, theme
from ui import icons


def color(value, alpha=None):
    c = QColor(value)
    if alpha is not None:
        c.setAlphaF(max(0.0, min(1.0, alpha)))
    return c


def font(px, weight=QFont.Weight.Normal):
    f = QFont()
    f.setFamilies(FONT_FAMILIES)
    f.setPixelSize(int(px))
    f.setWeight(weight)
    return f


BOLD = QFont.Weight.DemiBold
# Left stays left for painted text, also when the text is Arabic.
LEFT = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignAbsolute | Qt.AlignmentFlag.AlignVCenter
RIGHT = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignAbsolute | Qt.AlignmentFlag.AlignVCenter


def rounded(rect, r):
    path = QPainterPath()
    r = min(r, rect.width() / 2, rect.height() / 2)
    path.addRoundedRect(rect, r, r)
    return path


def paint_raised(p, rect, radius, hi, lo, pressed=False):
    """A lit surface: a contact shadow below, a top-to-bottom shade, light on the upper edge."""
    light = theme()["light"]
    p.setPen(Qt.PenStyle.NoPen)
    if not pressed:
        for i, a in ((3, .05), (2, .09), (1, .14)):
            p.fillPath(rounded(rect.translated(0, i), radius), color("#000", a * (.5 if light else 1.3)))
    g = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    g.setColorAt(0, QColor(lo if pressed else hi))
    g.setColorAt(1, QColor(hi if pressed else lo))
    p.fillPath(rounded(rect, radius), g)
    edge = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    if light:
        edge.setColorAt(0, color("#fff", 1))
        edge.setColorAt(1, color("#000", .14))
    else:
        edge.setColorAt(0, color("#fff", .05 if pressed else .20))
        edge.setColorAt(.5, color("#fff", .05))
        edge.setColorAt(1, color("#fff", .03))
    p.setPen(QPen(edge, 1))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(rounded(rect.adjusted(.5, .5, -.5, -.5), radius))


def paint_well(p, rect, radius, focus=False):
    """A surface cut into the island: dark, shaded under its upper edge, lit on its lower lip."""
    t = theme()
    p.setPen(Qt.PenStyle.NoPen)
    p.fillPath(rounded(rect.translated(0, 1), radius), color("#fff", .9 if t["light"] else .09))
    p.fillPath(rounded(rect, radius), QColor(t["well"]))
    p.save()
    p.setClipPath(rounded(rect, radius))
    p.setBrush(Qt.BrushStyle.NoBrush)
    for i, a in ((1, .30), (2, .18), (3, .08)):
        p.setPen(QPen(color("#000", a * (.35 if t["light"] else 1)), i * 1.6))
        p.drawPath(rounded(rect.adjusted(-.5, 0, .5, 6), radius))
    p.restore()
    if focus:
        p.setPen(QPen(QColor(t["accent"]), 1.4))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(rounded(rect.adjusted(.7, .7, -.7, -.7), radius))


def painter(widget):
    p = QPainter(widget)
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
    return p


def label(text="", role=None, wrap=False, align=None):
    w = QLabel(text)
    w.setTextFormat(Qt.TextFormat.PlainText)
    if role:
        w.setProperty("role", role)
    w.setWordWrap(wrap)
    if align:
        w.setAlignment(align)
    elif rtl() and role != "code":
        w.setAlignment(RIGHT)
    return w


def set_role(widget, role):
    if widget.property("role") != role:
        widget.setProperty("role", role)
        widget.style().unpolish(widget)
        widget.style().polish(widget)


class Elided(QLabel):
    """A one-line label that shortens with an ellipsis and keeps the whole text in its tooltip."""

    def __init__(self, text="", role=None):
        super().__init__()
        self.setTextFormat(Qt.TextFormat.PlainText)
        self._full = ""
        if role:
            self.setProperty("role", role)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        if rtl():
            self.setAlignment(RIGHT)
        self.setText(text)

    def setText(self, text):
        self._full = " ".join(str(text or "").split())
        self._fit()

    def _fit(self):
        shown = self.fontMetrics().elidedText(self._full, Qt.TextElideMode.ElideRight, max(0, self.width()))
        super().setText(shown)
        self.setToolTip(self._full if shown != self._full else "")

    def minimumSizeHint(self):
        return QSize(0, super().minimumSizeHint().height())

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()


class Card(QWidget):
    clicked = pyqtSignal()

    def __init__(self, radius=16, margins=(14, 12, 14, 12), spacing=6, horizontal=False, clickable=False):
        super().__init__()
        self.radius = radius
        self.tint = None
        self.clickable = clickable
        self.box = QHBoxLayout(self) if horizontal else QVBoxLayout(self)
        self.box.setContentsMargins(margins[0], margins[1], margins[2], margins[3] + 3)
        self.box.setSpacing(spacing)
        if clickable:
            self.setCursor(Qt.CursorShape.PointingHandCursor)

    def enterEvent(self, e):
        self.update()

    def leaveEvent(self, e):
        self.update()

    def mousePressEvent(self, e):
        if not self.clickable:
            e.ignore()

    def mouseReleaseEvent(self, e):
        if self.clickable and e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.pos()):
            self.clicked.emit()

    def paintEvent(self, e):
        t = theme()
        p = painter(self)
        r = QRectF(self.rect()).adjusted(1, 0, -1, -3)
        hi, lo = QColor(t["card_hi"]), QColor(t["card_lo"])
        if self.clickable and self.underMouse():
            hi, lo = hi.lighter(112), lo.lighter(112)
        paint_raised(p, r, self.radius, hi, lo)
        if self.tint:
            g = QLinearGradient(r.topLeft(), r.bottomRight())
            g.setColorAt(0, color(self.tint, .26))
            g.setColorAt(1, color(self.tint, .04))
            p.fillPath(rounded(r, self.radius), g)


class Button(QAbstractButton):
    """kind: "plain" (raised), "accent", "danger" or "ghost" (flat until hovered)."""

    def __init__(self, text="", icon=None, kind="plain", tip="", size=None, icon_size=17, round_=False):
        super().__init__()
        self.setText(text)
        self.icon_name, self.kind, self.icon_px, self.round = icon, kind, icon_size, round_
        self.tint = None
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setToolTip(tip)
        self.setAccessibleName(tip or text)
        if size:
            self.setFixedSize(size, size)

    def set_icon(self, name):
        if name != self.icon_name:
            self.icon_name = name
            self.update()

    def sizeHint(self):
        w = QFontMetricsF(font(13, BOLD)).horizontalAdvance(self.text()) if self.text() else 0
        w += self.icon_px if self.icon_name else 0
        w += 7 if self.icon_name and self.text() else 0
        return QSize(int(w + (28 if self.text() else 16)), 36)

    minimumSizeHint = sizeHint

    def enterEvent(self, e):
        self.update()

    def leaveEvent(self, e):
        self.update()

    def paintEvent(self, e):
        t = theme()
        p = painter(self)
        if not self.isEnabled():
            p.setOpacity(.4)
        down, hover = self.isDown() or self.isChecked(), self.underMouse() and self.isEnabled()
        ghost = self.kind == "ghost"
        r = QRectF(self.rect()).adjusted(1, 1, -1, -3 if not ghost else -1)
        radius = r.height() / 2 if self.round else min(11, r.height() / 2)
        fg = t["text"]
        if ghost:
            fg = t["text"] if hover or down else t["muted"]
            if hover or down:
                p.fillPath(rounded(r, radius), color("#000" if t["light"] else "#fff", .13 if down else .08))
        else:
            hi, lo = QColor(t["card_hi"]), QColor(t["card_lo"])
            if self.kind in ("accent", "danger"):
                base = QColor(t[self.kind])
                hi, lo, fg = base.lighter(112), base.darker(112), t["on_accent"] if self.kind == "accent" else "#2a0503"
                if self.kind == "danger" and t["light"]:
                    fg = "#ffffff"
            elif self.isChecked():
                hi, lo, fg = QColor(t["accent"]).lighter(112), QColor(t["accent"]).darker(112), t["on_accent"]
            elif hover:
                hi, lo = hi.lighter(114), lo.lighter(114)
            if hover and self.kind != "plain":
                hi = hi.lighter(106)
            if self.isDown():
                r.translate(0, 1)
            paint_raised(p, r, radius, hi, lo, pressed=self.isDown())
        if self.tint and not self.isDown():
            fg = self.tint
        if self.hasFocus():
            p.setPen(QPen(QColor(t["accent"]), 1.6))
            p.drawPath(rounded(r.adjusted(1, 1, -1, -1), radius))
        f = font(13, BOLD)
        fm, text = QFontMetricsF(f), self.text()
        tw = fm.horizontalAdvance(text) if text else 0
        gap = 7 if self.icon_name and text else 0
        iw = self.icon_px if self.icon_name else 0
        if text and tw + gap + iw > r.width() - 8:  # a long translation: the words matter more than the icon
            gap = iw = 0
            text = fm.elidedText(text, Qt.TextElideMode.ElideRight, r.width() - 8)
            tw = fm.horizontalAdvance(text)
        x = r.center().x() - (tw + gap + iw) / 2
        icon_x, text_x = (x + tw + gap, x) if rtl() else (x, x + iw + gap)
        if iw:
            icons.draw(p, self.icon_name, QColor(fg).name(), icon_x, r.center().y() - iw / 2, iw)
        if text:
            p.setFont(f)
            p.setPen(QColor(fg))
            p.drawText(QRectF(text_x, r.top(), tw + 2, r.height()), LEFT, text)


class Toggle(QAbstractButton):
    def __init__(self, checked=False, name=""):
        super().__init__()
        self.setCheckable(True)
        self.setChecked(checked)
        self.setAccessibleName(name)
        self.setFixedSize(46, 28)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, e):
        t = theme()
        p = painter(self)
        r = QRectF(1, 2, 44, 24)
        paint_well(p, r, 12, self.hasFocus())
        if self.isChecked():
            p.fillPath(rounded(r, 12), QColor(t["accent"]))
        knob = QRectF(r.right() - 22 if self.isChecked() else r.left() + 2, r.top() + 2, 20, 20)
        paint_raised(p, knob, 10, "#ffffff", "#d9dde4")


class Segmented(QWidget):
    changed = pyqtSignal(int)

    def __init__(self, items, index=0):
        """items: texts, or (icon, text) pairs."""
        super().__init__()
        self.items = [i if isinstance(i, tuple) else (None, i) for i in items]
        self.index = index
        self.setFixedHeight(34)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def _widths(self):
        m = QFontMetricsF(font(12.5, BOLD))
        return [m.horizontalAdvance(txt) + (20 if ic else 0) + 24 for ic, txt in self.items]

    def sizeHint(self):
        return QSize(int(sum(self._widths()) + 6), 34)

    minimumSizeHint = sizeHint

    def set_index(self, i, notify=False):
        if i != self.index:
            self.index = i
            self.update()
            if notify:
                self.changed.emit(i)

    def set_text(self, i, text):
        self.items[i] = (self.items[i][0], text)
        self.updateGeometry()
        self.update()

    def mousePressEvent(self, e):
        x = 3
        for i, w in enumerate(self._widths()):
            if x <= e.position().x() < x + w:
                self.set_index(i, True)
            x += w

    def paintEvent(self, e):
        t = theme()
        p = painter(self)
        paint_well(p, QRectF(self.rect()).adjusted(0, 0, 0, -1), 12)
        p.setFont(font(12.5, BOLD))
        x = 3.0
        for i, ((ic, txt), w) in enumerate(zip(self.items, self._widths())):
            r = QRectF(x, 3, w, self.height() - 8)
            on = i == self.index
            if on:
                paint_raised(p, r, 9, t["card_hi"], t["card_lo"])
            c = t["text"] if on else t["muted"]
            tx = x + 12
            if ic:
                icons.draw(p, ic, c, tx, r.center().y() - 7.5, 15)
                tx += 20
            p.setPen(QColor(c))
            p.drawText(QRectF(tx, r.top(), w, r.height()), LEFT, txt)
            x += w


class Level(QWidget):
    """A sunken track with a lit fill. Draggable when `interactive`."""
    moved = pyqtSignal(float)
    released = pyqtSignal(float)

    def __init__(self, value=0.0, interactive=False, tint=None, thickness=8, name=""):
        super().__init__()
        self.value, self.interactive, self.tint, self.thickness = value, interactive, tint, thickness
        self.dragging = False
        self.setFixedHeight(22 if interactive else thickness + 3)
        self.setMinimumWidth(40)
        self.setAccessibleName(name)
        if interactive:
            self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_value(self, v):
        v = max(0.0, min(1.0, float(v)))
        if not self.dragging and abs(v - self.value) > .0005:
            self.value = v
            self.update()

    def _at(self, e):
        self.value = max(0.0, min(1.0, e.position().x() / max(1, self.width())))
        self.update()

    def mousePressEvent(self, e):
        if not self.interactive:
            return e.ignore()
        self.dragging = True
        self._at(e)
        self.moved.emit(self.value)

    def mouseMoveEvent(self, e):
        if self.dragging:
            self._at(e)
            self.moved.emit(self.value)

    def mouseReleaseEvent(self, e):
        if self.dragging:
            self.dragging = False
            self.released.emit(self.value)
            self.update()

    def enterEvent(self, e):
        self.update()

    def leaveEvent(self, e):
        self.update()

    def paintEvent(self, e):
        t = theme()
        p = painter(self)
        h = self.thickness
        r = QRectF(0, (self.height() - h) / 2, self.width(), h)
        paint_well(p, r, h / 2)
        if self.value > .002:
            fill = QRectF(r.left(), r.top(), max(h, r.width() * self.value), h)
            base = QColor(self.tint or t["accent"])
            g = QLinearGradient(fill.topLeft(), fill.bottomLeft())
            g.setColorAt(0, base.lighter(125))
            g.setColorAt(1, base.darker(108))
            p.fillPath(rounded(fill, h / 2), g)
        if self.interactive and (self.dragging or self.underMouse()):
            cx = min(max(8, r.width() * self.value), r.width() - 8)
            paint_raised(p, QRectF(cx - 7, self.height() / 2 - 7, 14, 14), 7, "#ffffff", "#d5dae2")


class Spectrum(QWidget):
    """Bars that follow the real output level when there is one, and idle down when paused."""

    def __init__(self, bars=5, tint=None):
        super().__init__()
        self.bars, self.tint = bars, tint
        self.playing, self.level, self.shown, self.phase = False, None, 0.0, 0.0
        self.setFixedSize(bars * 7, 26)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)

    def set_state(self, playing, level=None):
        self.playing, self.level = playing, level
        self._sync()

    def _sync(self):
        run = self.isVisible() and (self.playing or self.shown > .02)
        if run and not self.timer.isActive():
            self.timer.start(40)
        elif not run:
            self.timer.stop()

    def showEvent(self, e):
        self._sync()

    def hideEvent(self, e):
        self.timer.stop()

    def _tick(self):
        target = 0.0 if not self.playing else (.7 if self.level is None else min(1.0, self.level * 1.5))
        self.shown += (target - self.shown) * .35
        self.phase += .28
        self._sync()
        self.update()

    def paintEvent(self, e):
        p = painter(self)
        paint_bars(p, QRectF(self.rect()), self.bars, self.phase, self.shown, self.tint or theme()["accent"])


def paint_bars(p, rect, n, phase, amount, tint):
    p.setPen(Qt.PenStyle.NoPen)
    step = rect.width() / n
    for i in range(n):
        k = .5 + .5 * math.sin(phase * (1 + i * .13) + i * 1.7)
        h = 4 + (rect.height() - 4) * amount * (.25 + .75 * k)
        p.fillPath(rounded(QRectF(rect.left() + i * step + (step - 3.6) / 2, rect.center().y() - h / 2, 3.6, h), 2),
                   QColor(tint))


class Tile(QWidget):
    """A square with an icon or a picture, used for artwork, apps and list rows."""

    def __init__(self, icon="music", size=40, tint=None, radius=None):
        super().__init__()
        self.icon_name, self.tint, self.pm = icon, tint, None
        self.radius = radius or size * .28
        self.setFixedSize(size, size + 4)
        self.px = size

    def set(self, icon=None, pixmap=None, tint=None):
        self.icon_name, self.pm, self.tint = icon or self.icon_name, pixmap, tint or self.tint
        self.update()

    def paintEvent(self, e):
        paint_tile(painter(self), QRectF(0, 0, self.px, self.px), self.radius, self.icon_name, self.tint, self.pm)


def paint_tile(p, r, radius, icon=None, tint=None, pm=None):
    t = theme()
    base = QColor(tint or t["accent"])
    if pm is not None and not pm.isNull():
        paint_raised(p, r, radius, t["card_hi"], t["card_lo"])
        p.save()
        p.setClipPath(rounded(r, radius))
        side = min(pm.width(), pm.height())
        p.drawPixmap(r, pm, QRectF((pm.width() - side) / 2, (pm.height() - side) / 2, side, side))
        p.restore()
        p.setPen(QPen(color("#fff", .22), 1))
        p.drawPath(rounded(r.adjusted(.5, .5, -.5, -.5), radius))
        return
    hi, lo = mix(t["card_hi"], base, .34), mix(t["card_lo"], base, .16)
    paint_raised(p, r, radius, hi, lo)
    if icon:
        s = r.width() * .52
        ink = base.lighter(118) if not t["light"] else base.darker(115)
        icons.draw(p, icon, ink.name(), r.center().x() - s / 2, r.center().y() - s / 2, s)


def mix(a, b, k):
    a, b = QColor(a), QColor(b)
    return QColor(*(round(x + (y - x) * k) for x, y in zip(a.getRgb()[:3], b.getRgb()[:3])))


class Chart(QWidget):
    """A line with a shaded area under it. Values run 0 to 1; each series is (values, tint)."""

    def __init__(self, points=60):
        super().__init__()
        self.points, self.series = points, []
        self.setMinimumHeight(60)

    def set_series(self, series):
        self.series = series
        self.update()

    def paintEvent(self, e):
        p = painter(self)
        r = QRectF(self.rect()).adjusted(0, 0, 0, -1)
        paint_well(p, r, 12)
        p.setClipPath(rounded(r, 12))
        inner = r.adjusted(0, 10, 0, -4)
        for values, tint in self.series:
            values = list(values)[-self.points:]
            if len(values) < 2:
                continue
            step = inner.width() / (self.points - 1)
            x0 = inner.right() - step * (len(values) - 1)
            pts = [QPointF(x0 + i * step, inner.bottom() - v * inner.height()) for i, v in enumerate(values)]
            line = QPainterPath(pts[0])
            for a, b in zip(pts, pts[1:]):
                mid = (a.x() + b.x()) / 2
                line.cubicTo(QPointF(mid, a.y()), QPointF(mid, b.y()), b)
            area = QPainterPath(line)
            area.lineTo(pts[-1].x(), r.bottom())
            area.lineTo(pts[0].x(), r.bottom())
            g = QLinearGradient(inner.topLeft(), r.bottomLeft())
            g.setColorAt(0, color(tint, .42))
            g.setColorAt(1, color(tint, .02))
            p.fillPath(area, g)
            p.setPen(QPen(QColor(tint), 2, cap=Qt.PenCapStyle.RoundCap))
            p.drawPath(line)


class Field(QWidget):
    """A text input set into the surface."""
    submitted = pyqtSignal(str)

    def __init__(self, placeholder="", icon=None, text="", secret=False):
        super().__init__()
        self.icon_name = icon
        row = QHBoxLayout(self)
        row.setContentsMargins(36 if icon else 14, 0, 12, 1)
        self.edit = QLineEdit(text)
        self.edit.setPlaceholderText(placeholder)
        self.edit.setAccessibleName(placeholder)
        if secret:
            self.edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.edit.returnPressed.connect(lambda: self.submitted.emit(self.edit.text()))
        self.edit.installEventFilter(self)
        row.addWidget(self.edit)
        self.setFixedHeight(40)
        self.setFocusProxy(self.edit)

    def eventFilter(self, obj, e):
        if e.type() in (e.Type.FocusIn, e.Type.FocusOut):
            self.update()
        return False

    def text(self):
        return self.edit.text()

    def paintEvent(self, e):
        p = painter(self)
        r = QRectF(self.rect()).adjusted(0, 0, 0, -1)
        paint_well(p, r, 13, self.edit.hasFocus())
        if self.icon_name:
            icons.draw(p, self.icon_name, theme()["faint"], 12, r.center().y() - 8, 16)


class Combo(QComboBox):
    def __init__(self, width=200):
        super().__init__()
        self.setMinimumWidth(width)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def wheelEvent(self, e):
        e.ignore()  # scrolling the page must not change a setting

    def paintEvent(self, e):
        super().paintEvent(e)
        x = 12 if self.layoutDirection() == Qt.LayoutDirection.RightToLeft else self.width() - 26
        icons.draw(painter(self), "down", theme()["muted"], x, self.height() / 2 - 7, 14)


class Stepper(QWidget):
    changed = pyqtSignal(int)

    def __init__(self, value, low, high, step=1, suffix="", name=""):
        super().__init__()
        self.value, self.low, self.high, self.step, self.suffix = int(value), low, high, step, suffix
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        self.less = Button(icon="minus", tip=tr("Less: {name}", name=name), size=34, icon_size=14)
        self.more = Button(icon="plus", tip=tr("More: {name}", name=name), size=34, icon_size=14)
        self.text = label("", "strong", align=Qt.AlignmentFlag.AlignCenter)
        self.text.setFixedWidth(70)
        for w, n in ((self.less, -1), (self.more, 1)):
            w.setAutoRepeat(True)
            w.clicked.connect(lambda _=False, n=n: self._add(n))
        for w in (self.less, self.text, self.more):
            row.addWidget(w)
        self._show()

    def _show(self):
        self.text.setText(f"{self.value}{self.suffix}")
        self.less.setEnabled(self.value > self.low)
        self.more.setEnabled(self.value < self.high)

    def _add(self, n):
        self.value = max(self.low, min(self.high, self.value + n * self.step))
        self._show()
        self.changed.emit(self.value)


class Scroll(QScrollArea):
    """A vertical list. Swallows the wheel while it can scroll, so that the island keeps its tab."""

    def __init__(self, spacing=8):
        super().__init__()
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.body = QWidget()
        self.box = QVBoxLayout(self.body)
        self.box.setContentsMargins(0, 0, 4, 0)
        self.box.setSpacing(spacing)
        self.setWidget(self.body)

    def wheelEvent(self, e):
        super().wheelEvent(e)
        if self.verticalScrollBar().maximum() > 0:
            e.accept()

    def clear(self):
        clear_layout(self.box)


def clear_layout(box):
    while box.count():
        item = box.takeAt(0)
        if item.widget():
            item.widget().hide()
            item.widget().deleteLater()
        elif item.layout():
            clear_layout(item.layout())


def empty_state(icon, title, text, button=None, on_click=None):
    w = QWidget()
    box = QVBoxLayout(w)
    box.setContentsMargins(20, 6, 20, 10)
    box.setSpacing(4)
    box.addStretch()
    box.addWidget(Tile(icon, 44), 0, Qt.AlignmentFlag.AlignHCenter)
    box.addSpacing(4)
    box.addWidget(label(title, "strong", align=Qt.AlignmentFlag.AlignCenter))
    box.addWidget(label(text, "small", wrap=True, align=Qt.AlignmentFlag.AlignCenter))
    if button:
        b = Button(button)
        b.clicked.connect(lambda: on_click())
        box.addSpacing(6)
        box.addWidget(b, 0, Qt.AlignmentFlag.AlignHCenter)
    box.addStretch()
    return w


def dominant_color(pm):
    """The liveliest colour of a picture, to light the panel with."""
    if pm is None or pm.isNull():
        return None
    img = pm.toImage().scaled(12, 12, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    best, score = None, -1.0
    for y in range(12):
        for x in range(12):
            c = img.pixelColor(x, y)
            s = c.hsvSaturationF() * (.35 + c.valueF())
            if s > score:
                best, score = c, s
    h, s, v = max(0.0, best.hsvHueF()), best.hsvSaturationF(), best.valueF()
    return QColor.fromHsvF(h, min(.75, s), max(.72, v))


def ago(seconds):
    s = max(0, int(seconds))
    if s < 60:
        return tr("now")
    if s < 3600:
        return tr("{n}m ago", n=s // 60)
    if s < 86400:
        return tr("{n}h ago", n=s // 3600)
    return tr("{n}d ago", n=s // 86400)


def clock(seconds):
    s = max(0, int(seconds))
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def pixmap_from_bytes(data):
    pm = QPixmap()
    return pm if data and pm.loadFromData(data) else None
