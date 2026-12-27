"""The island's body: its outline, its shadows, the light on it and its rim."""
from functools import lru_cache

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (QColor, QConicalGradient, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap,
                         QRadialGradient)
from PyQt6.QtWidgets import QGraphicsBlurEffect, QGraphicsPixmapItem, QGraphicsScene

from styles import RIMS, theme
from ui.widgets import color, rounded


def outline(rect, radius, notch=False, ear=10.0):
    if not notch:
        return rounded(rect, radius)
    radius = min(radius, rect.height() / 2, rect.width() / 2)
    ear = min(ear, rect.height() - radius)
    x0, x1, y0, y1 = rect.left(), rect.right(), rect.top(), rect.bottom()
    p = QPainterPath(QPointF(x0 - ear, y0))
    p.quadTo(x0, y0, x0, y0 + ear)
    p.lineTo(x0, y1 - radius)
    p.quadTo(x0, y1, x0 + radius, y1)
    p.lineTo(x1 - radius, y1)
    p.quadTo(x1, y1, x1, y1 - radius)
    p.lineTo(x1, y0 + ear)
    p.quadTo(x1, y0, x1 + ear, y0)
    p.closeSubpath()
    return p


@lru_cache(maxsize=48)
def _shadow(radius, blur):
    """A blurred rounded square, to be stretched like a picture frame. Black, at full strength."""
    corner = radius + 2 * blur
    side = 2 * corner + 4
    src = QPixmap(side, side)
    src.fill(Qt.GlobalColor.transparent)
    p = QPainter(src)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.fillPath(rounded(QRectF(2 * blur, 2 * blur, side - 4 * blur, side - 4 * blur), radius), QColor("#000"))
    p.end()
    scene, item, effect = QGraphicsScene(), QGraphicsPixmapItem(src), QGraphicsBlurEffect()
    effect.setBlurRadius(blur * 2)
    effect.setBlurHints(QGraphicsBlurEffect.BlurHint.QualityHint)
    item.setGraphicsEffect(effect)
    scene.addItem(item)
    out = QPixmap(side, side)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    scene.render(p, QRectF(0, 0, side, side), QRectF(0, 0, side, side))
    p.end()
    return out, corner


def _frame(p, rect, radius, blur):
    pm, c = _shadow(int(radius), blur)
    s, o = pm.width(), rect.adjusted(-2 * blur, -2 * blur, 2 * blur, 2 * blur)
    cx, cy = min(c, o.width() / 2), min(c, o.height() / 2)
    xs = ((o.left(), cx, 0, cx), (o.left() + cx, o.width() - 2 * cx, c, 4), (o.right() - cx, cx, s - cx, cx))
    ys = ((o.top(), cy, 0, cy), (o.top() + cy, o.height() - 2 * cy, c, 4), (o.bottom() - cy, cy, s - cy, cy))
    for x, w, sx, sw in xs:
        for y, h, sy, sh in ys:
            if w > 0 and h > 0:
                p.drawPixmap(QRectF(x, y, w, h), pm, QRectF(sx, sy, sw, sh))


def paint_shadow(p, rect, radius, depth=1.0, path=None):
    """A wide soft shadow that falls downwards, and a tight one where the island meets the desktop.

    path: the body, left out of the shadow when it is see-through.
    """
    p.save()
    if path is not None:
        around = QPainterPath()
        around.addRect(rect.adjusted(-90, -90, 90, 90))
        p.setClipPath(around.subtracted(path))
    k = .6 if theme()["light"] else 1.0
    p.setOpacity(.50 * k * (.6 + .4 * depth))
    _frame(p, rect.adjusted(3, 0, -3, 0).translated(0, 3 + 8 * depth), radius, 12)
    p.setOpacity(.42 * k)
    _frame(p, rect.translated(0, 1.5), radius, 3)
    p.restore()


def paint_body(p, path, rect, tint=None, glow=0.0, opacity=1.0):
    t = theme()
    g = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    g.setColorAt(0, color(t["top"], opacity))
    g.setColorAt(1, color(t["bottom"], min(1.0, opacity + .06)))
    p.setPen(Qt.PenStyle.NoPen)
    p.fillPath(path, g)
    if tint and glow > .01:
        r = QRadialGradient(QPointF(rect.left() + rect.width() * .16, rect.top() + rect.height() * .42),
                            max(rect.width() * .62, 80))
        strength = (.20 if t["light"] else .30) * glow
        r.setColorAt(0, color(tint, strength))
        r.setColorAt(.5, color(tint, strength * .36))
        r.setColorAt(1, color(tint, 0))
        p.fillPath(path, r)


def paint_rim(p, path, rect, rim="hairline", glow=False, angle=0.0):
    t = theme()
    p.setBrush(Qt.BrushStyle.NoBrush)
    colors = RIMS.get(rim, RIMS["hairline"])[1]
    if colors:
        g = QConicalGradient(rect.center(), angle)
        for i, c in enumerate(colors):
            g.setColorAt(i / (len(colors) - 1), QColor(c))
        if glow:
            p.save()
            for w, a in ((14, .06), (9, .10), (5, .18)):
                p.setOpacity(a)
                p.setPen(QPen(g, w))
                p.drawPath(path)
            p.restore()
        p.setPen(QPen(g, 2))
        p.drawPath(path)
        return
    edge = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    if t["light"]:
        edge.setColorAt(0, color("#fff", .95))
        edge.setColorAt(1, color("#000", .16))
    else:
        edge.setColorAt(0, color("#fff", .30))
        edge.setColorAt(.35, color("#fff", .10))
        edge.setColorAt(1, color("#fff", .06))
    p.setPen(QPen(edge, 1.2))
    p.drawPath(path)
