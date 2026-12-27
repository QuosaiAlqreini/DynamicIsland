"""Line icons drawn on a 24px grid, plus the small shaded weather pictures."""
from functools import lru_cache

from PyQt6.QtCore import QByteArray, QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QGuiApplication, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PyQt6.QtSvg import QSvgRenderer

_CLOUD = "M7 18a4 4 0 0 1-.4-8A6 6 0 0 1 18 9.6 4.2 4.2 0 0 1 17.6 18z"
ICONS = {
    "music": '<path d="M9 18V6l11-2v12"/><circle cx="6" cy="18" r="3"/><circle cx="17" cy="16" r="3"/>',
    "agents": '<path d="M12 3v5M12 16v5M3 12h5M16 12h5M5.6 5.6l3.6 3.6M14.8 14.8l3.6 3.6M5.6 18.4l3.6-3.6M14.8 9.2l3.6-3.6"/>',
    "chat": '<path d="M5 5h14a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-7l-5 4v-4H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2z"/>',
    "weather": f'<path d="{_CLOUD}"/>',
    "calendar": '<rect x="4" y="5" width="16" height="15" rx="3"/><path d="M4 10h16M8 3v4M16 3v4"/>',
    "clock": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7v5l3.5 2"/>',
    "timer": '<circle cx="12" cy="13.5" r="7.5"/><path d="M12 9.5v4M9.5 3h5"/>',
    "system": '<path d="M3 12h4l3-8 4 16 3-8h4"/>',
    "sync": '<path d="M20 11a8 8 0 0 0-14-4.5L4 9M4 4v5h5M4 13a8 8 0 0 0 14 4.5l2-2.5M20 20v-5h-5"/>',
    "bell": '<path d="M6 10a6 6 0 0 1 12 0c0 5 2 6 2 7H4c0-1 2-2 2-7zM10 20.5a2.3 2.3 0 0 0 4 0"/>',
    "folder": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2.5h8a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    "file": '<path d="M7 3h7l5 5v11a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2zM14 3v5h5"/>',
    "clipboard": '<rect x="5" y="5" width="14" height="16" rx="2.5"/><rect x="9" y="3" width="6" height="4" rx="1.3"/><path d="M9 12h6M9 16h4"/>',
    "github": '<circle cx="6.5" cy="6" r="2.5"/><circle cx="6.5" cy="18" r="2.5"/><circle cx="17.5" cy="8" r="2.5"/><path d="M6.5 8.5v7M17.5 10.5c0 4-6 3-10 5.5"/>',
    "issue": '<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="1.2" fill="currentColor"/>',
    "commit": '<circle cx="12" cy="12" r="3.5"/><path d="M2.5 12h6M15.5 12h6"/>',
    "tag": '<path d="M4 4h8l8.5 8.5-8 8L4 12z"/><circle cx="8.5" cy="8.5" r="1.2"/>',
    "drop": '<path d="M12 3c4 5 6.5 7.8 6.5 11.3a6.5 6.5 0 0 1-13 0C5.5 10.8 8 8 12 3z"/>',
    "tools": '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
    "search": '<circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5L21 21"/>',
    "grid": '<rect x="4" y="4" width="6.5" height="6.5" rx="1.8"/><rect x="13.5" y="4" width="6.5" height="6.5" rx="1.8"/><rect x="4" y="13.5" width="6.5" height="6.5" rx="1.8"/><rect x="13.5" y="13.5" width="6.5" height="6.5" rx="1.8"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M10.2 5.3L10.4 2.8L13.6 2.8L13.8 5.3L15.4 6.0L17.4 4.4L19.6 6.6L18.0 8.6L18.7 10.2L21.2 10.4L21.2 13.6L18.7 13.8L18.0 15.4L19.6 17.4L17.4 19.6L15.4 18.0L13.8 18.7L13.6 21.2L10.4 21.2L10.2 18.7L8.6 18.0L6.6 19.6L4.4 17.4L6.0 15.4L5.3 13.8L2.8 13.6L2.8 10.4L5.3 10.2L6.0 8.6L4.4 6.6L6.6 4.4L8.6 6.0z"/>',
    "up": '<path d="M6 14.5L12 8.5l6 6"/>', "down": '<path d="M6 9.5l6 6 6-6"/>',
    "pin": '<path d="M9 3h6l-1 6 3.5 4h-11L10 9zM12 13v8"/>',
    "play": '<path d="M7.5 4.8v14.4L19.5 12z" fill="currentColor"/>',
    "pause": '<path d="M8 5v14M16 5v14" stroke-width="4"/>',
    "next": '<path d="M5 5.5v13L14.5 12z" fill="currentColor"/><path d="M18.5 5.5v13" stroke-width="2.5"/>',
    "prev": '<path d="M19 5.5v13L9.5 12z" fill="currentColor"/><path d="M5.5 5.5v13" stroke-width="2.5"/>',
    "volume": '<path d="M4 9.5h3.5L12 5.5v13l-4.5-4H4z"/><path d="M15.5 9a4 4 0 0 1 0 6M18 6.5a8 8 0 0 1 0 11"/>',
    "mute": '<path d="M4 9.5h3.5L12 5.5v13l-4.5-4H4zM16 9.5l5 5M21 9.5l-5 5"/>',
    "camera": '<path d="M4 8h3.5L9 5.5h6L16.5 8H20a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V9a1 1 0 0 1 1-1z"/><circle cx="12" cy="13" r="3.5"/>',
    "send": '<path d="M12 20V5M5.5 11.5L12 5l6.5 6.5"/>',
    "stop": '<rect x="7" y="7" width="10" height="10" rx="2" fill="currentColor"/>',
    "close": '<path d="M6.5 6.5l11 11M17.5 6.5l-11 11"/>',
    "check": '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    "left": '<path d="M14.5 6L8.5 12l6 6"/>', "right": '<path d="M9.5 6l6 6-6 6"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>', "minus": '<path d="M5 12h14"/>',
    "trash": '<path d="M4 7h16M9 7V4.5h6V7M6.5 7l1 13h9l1-13"/>',
    "copy": '<rect x="8" y="8" width="12" height="12" rx="2.5"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/>',
    "scissors": '<circle cx="6" cy="7" r="2.5"/><circle cx="6" cy="17" r="2.5"/><path d="M8.2 8.5L20 17M8.2 15.5L20 7"/>',
    "terminal": '<rect x="3" y="4.5" width="18" height="15" rx="3"/><path d="M7 9.5l3 2.5-3 2.5M13 15h4"/>',
    "calculator": '<rect x="5" y="3" width="14" height="18" rx="3"/><path d="M9 7.5h6M9 12.5h.1M12 12.5h.1M15 12.5h.1M9 16.5h.1M12 16.5h.1M15 16.5h.1"/>',
    "moon": '<path d="M19.5 14.5A8 8 0 0 1 9.5 4.5a8 8 0 1 0 10 10z"/>',
    "code": '<path d="M8.5 7L3.5 12l5 5M15.5 7l5 5-5 5"/>',
    "wand": '<path d="M4 20L15 9M17 3v4M15 5h4M19.5 11v3M18 12.5h3M9 4v3M7.5 5.5h3"/>',
    "review": '<path d="M12 3l7.5 3v5.5c0 4.5-3 7.5-7.5 9.5-4.5-2-7.5-5-7.5-9.5V6zM8.8 12l2.3 2.3 4.2-4.6"/>',
    "info": '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5M12 8h.1"/>',
    "warning": '<path d="M12 4l9 16H3zM12 10v4.5M12 17.2h.1"/>',
    "error": '<circle cx="12" cy="12" r="8.5"/><path d="M9 9l6 6M15 9l-6 6"/>',
    "battery": '<rect x="3" y="8" width="16" height="9" rx="2.5"/><path d="M21.5 11v3M6.5 11v3"/>',
    "charging": '<path d="M13 3L5.5 13.5H12L11 21l7.5-10.5H12z"/>',
    "bluetooth": '<path d="M7 7.5l10 9-5 4.5V3l5 4.5-10 9"/>',
    "speaker": '<rect x="6" y="3" width="12" height="18" rx="3"/><circle cx="12" cy="14.5" r="3.2"/><path d="M12 7.2h.1"/>',
    "mouse": '<rect x="6.5" y="3" width="11" height="18" rx="5.5"/><path d="M12 7v3.5"/>',
    "keyboard": '<rect x="2.5" y="6" width="19" height="12" rx="2.5"/><path d="M6.5 10h.1M10 10h.1M14 10h.1M17.5 10h.1M8 14h8"/>',
    "gamepad": '<path d="M7.5 7h9a5 5 0 0 1 4.9 4l.9 4.6a2.6 2.6 0 0 1-4.6 2L15.500 15h-7l-2.200 2.600a2.6 2.6 0 0 1-4.600-2L2.600 11a5 5 0 0 1 4.900-4zM8 9.500v3M6.500 11h3M16 11h.1"/>',
    "phone": '<rect x="7" y="2.5" width="10" height="19" rx="2.5"/><path d="M11 18.500h2"/>',
    "watch": '<rect x="6.5" y="6.5" width="11" height="11" rx="3"/><path d="M9 6.500L9.700 3h4.600L15 6.500M9 17.500l.7 3.500h4.600l.7-3.500M12 10v2.200l1.500.8"/>',
    "download": '<path d="M12 4v11M7 10.5l5 5 5-5M5 20h14"/>', "upload": '<path d="M12 16V5M7 9.5l5-5 5 5M5 20h14"/>',
    "mail": '<rect x="3" y="5.5" width="18" height="13.5" rx="2.5"/><path d="M4 7.5l8 6 8-6"/>',
    "call": '<path d="M6 3.5h3l1.5 4.5-2 1.5a12 12 0 0 0 6 6l1.5-2 4.5 1.5v3a2 2 0 0 1-2 2A15.5 15.5 0 0 1 4 5.5a2 2 0 0 1 2-2z"/>',
    "heart": '<path d="M12 20S4 15 4 9.3A4.2 4.2 0 0 1 12 7.5a4.2 4.2 0 0 1 8 1.8C20 15 12 20 12 20z"/>',
    "star": '<path d="M12 3.5l2.6 5.5 6 .8-4.4 4.1 1.1 6L12 17l-5.3 2.9 1.1-6L3.4 9.8l6-.8z"/>',
    "mic": '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3"/>',
    "location": '<path d="M12 21s7-6 7-11.5a7 7 0 0 0-14 0C5 15 12 21 12 21z"/><circle cx="12" cy="9.5" r="2.5"/>',
    "wifi": '<path d="M3.5 9.5a12.5 12.5 0 0 1 17 0M6.5 13a8 8 0 0 1 11 0M9.5 16.5a3.7 3.7 0 0 1 5 0M12 19.5h.1"/>',
    "bluetooth": '<path d="M7 7.5l10 9-5 4.5V3l5 4.5-10 9"/>',
    "headphones": '<path d="M4 17v-4a8 8 0 0 1 16 0v4"/><rect x="3.5" y="14" width="4" height="6.5" rx="1.8"/><rect x="16.5" y="14" width="4" height="6.5" rx="1.8"/>',
    "video": '<rect x="3" y="6.5" width="12" height="11" rx="2.5"/><path d="M15 11l6-3.5v9L15 13z"/>',
    "palette": '<path d="M12 3.5a8.5 8.5 0 1 0 0 17c1.8 0 1.5-1.5 1-2.5-.6-1.3.3-2.5 1.7-2.5H17a3.5 3.5 0 0 0 3.5-3.5c0-5-4-8.5-8.5-8.5z"/><path d="M8 10h.1M12 7.5h.1M16 10h.1" stroke-width="2.6"/>',
    "dock": '<rect x="3" y="4.5" width="18" height="15" rx="3"/><path d="M8 16h8" stroke-width="2.6"/>',
}


@lru_cache(maxsize=600)
def pixmap(name, color, size, dpr=None):
    dpr = dpr or _dpr()
    body = ICONS.get(name, ICONS["info"]).replace("currentColor", color)
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
           f'stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">{body}</svg>')
    pm = QPixmap(round(size * dpr), round(size * dpr))
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    QSvgRenderer(QByteArray(svg.encode())).render(p)
    p.end()
    pm.setDevicePixelRatio(dpr)
    return pm


def _dpr():
    app = QGuiApplication.instance()
    return max(2.0, app.devicePixelRatio()) if app else 2.0


def icon(name, color, size=18):
    return QIcon(pixmap(name, color, size))


def draw(p, name, color, x, y, size):
    p.drawPixmap(QRectF(x, y, size, size), pixmap(name, color, int(round(size))),
                 QRectF(pixmap(name, color, int(round(size))).rect()))


def _cloud(p, x, y, w, top, bottom):
    path = QPainterPath()
    h = w * 0.6
    path.setFillRule(Qt.FillRule.WindingFill)
    path.addRoundedRect(QRectF(x, y + h * 0.5, w, h * 0.5), h * 0.25, h * 0.25)
    path.addEllipse(QRectF(x + w * 0.12, y + h * 0.22, w * 0.4, w * 0.4))
    path.addEllipse(QRectF(x + w * 0.36, y, w * 0.48, w * 0.48))
    g = QLinearGradient(QPointF(0, y), QPointF(0, y + h))
    g.setColorAt(0, QColor(top))
    g.setColorAt(1, QColor(bottom))
    p.setPen(Qt.PenStyle.NoPen)
    p.fillPath(path.simplified(), g)


@lru_cache(maxsize=80)
def weather(kind, size):
    """kind: sun, moon, partly, partly-night, cloud, fog, rain, snow or storm."""
    dpr = _dpr()
    pm = QPixmap(round(size * dpr), round(size * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(size / 24, size / 24)

    def disc(cx, cy, r, a, b):
        g = QLinearGradient(QPointF(cx - r, cy - r), QPointF(cx + r, cy + r))
        g.setColorAt(0, QColor(a))
        g.setColorAt(1, QColor(b))
        path = QPainterPath()
        path.addEllipse(QPointF(cx, cy), r, r)
        return path, g

    if kind in ("sun", "partly"):
        path, g = disc(12, 12, 8, "#ffe28a", "#ff9f2e") if kind == "sun" else disc(15.5, 8, 5.5, "#ffe28a", "#ff9f2e")
        p.fillPath(path, g)
    elif kind in ("moon", "partly-night"):
        cx, cy, r = (12, 12, 8) if kind == "moon" else (15.5, 8, 5.5)
        path, g = disc(cx, cy, r, "#f3f0ff", "#a9a5e0")
        cut, _ = disc(cx + r * 0.5, cy - r * 0.35, r * 0.82, "#000", "#000")
        p.fillPath(path.subtracted(cut), g)
    if kind.startswith("partly"):
        _cloud(p, 2, 8.5, 17, "#ffffff", "#b9c4d6")
    elif kind == "cloud":
        _cloud(p, 7, 4.5, 15, "#b8c2d2", "#8290a6")
        _cloud(p, 2, 8, 17, "#ffffff", "#b9c4d6")
    elif kind == "fog":
        _cloud(p, 3.5, 3, 17, "#e8ecf2", "#a9b4c6")
        p.setPen(QPen(QColor("#a9b4c6"), 1.7, cap=Qt.PenCapStyle.RoundCap))
        for y, a, b in ((16.5, 4, 20), (20, 7, 17)):
            p.drawLine(QPointF(a, y), QPointF(b, y))
    elif kind in ("rain", "snow", "storm"):
        _cloud(p, 3, 3, 18, "#e3e9f3", "#8d9bb3")
        if kind == "rain":
            p.setPen(QPen(QColor("#55aefc"), 1.9, cap=Qt.PenCapStyle.RoundCap))
            for x in (8, 12.5, 17):
                p.drawLine(QPointF(x, 16.5), QPointF(x - 1.6, 20.5))
        elif kind == "snow":
            p.setBrush(QColor("#bfe3ff"))
            for x, y in ((7.5, 17), (12, 20), (16.5, 17)):
                p.drawEllipse(QPointF(x, y), 1.4, 1.4)
        else:
            bolt = QPainterPath(QPointF(13.5, 13))
            for x, y in ((9, 18.5), (12, 18.5), (10.5, 23), (16, 16.5), (12.8, 16.5)):
                bolt.lineTo(x, y)
            p.fillPath(bolt, QColor("#ffc93d"))
    p.end()
    return pm
