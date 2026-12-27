"""What the closed island shows: one line, chosen by what matters most right now."""
import time
from datetime import datetime

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QFontMetricsF, QPen

from i18n import day_name, tr
from styles import theme
from ui import icons
from ui.widgets import BOLD, LEFT, clock, font, paint_bars, paint_tile, paint_well, rounded

HEIGHT, ALERT_HEIGHT = 40, 64
MIN_WIDTH, MAX_WIDTH, ALERT_MAX = 132, 380, 460


def resolve(value, default="accent"):
    t = theme()
    return t.get(value, value) if value else t[default]


def content(hub, alert=None, volume=None):
    """key says which kind of line it is, so that the island only fades when the kind changes."""
    if alert:
        return {"key": f"alert{alert['time']}", "alert": True, "icon": alert["icon"], "tint": resolve(alert["color"]),
                "title": alert["title"], "sub": alert["subtitle"], "module": alert["module"], "raw": alert}
    if volume:
        level, muted = volume
        return {"key": "volume", "icon": "mute" if muted else "volume", "tint": theme()["text"], "title": "",
                "level": 0 if muted else level, "right": tr("Muted") if muted else f"{level * 100:.0f}%", "module": "tools"}
    off = hub.config.get("disabled_modules")
    session = hub.agents.current() if "agents" not in off else None
    if hub.agents.permissions or (session and session["state"] == "waiting"):
        n = len(hub.agents.permissions)
        return {"key": "waiting", "icon": "warning", "tint": theme()["warning"], "title": tr("Waiting for you"),
                "sub": session["project"] if session else "Claude Code", "right": str(n) if n > 1 else "",
                "module": "agents"}
    items = hub.activities.ordered() if "activities" not in off else []
    if items:
        a = items[0]
        return {"key": f"activity{a['id']}", "icon": a["icon"], "tint": resolve(a["color"]), "module": "activities",
                "title": a["title"] or tr("In progress"), "level": a["progress"],
                "right": f"{a['progress'] * 100:.0f}%" if a["progress"] is not None else ""}
    if session:
        return {"key": f"agent{session['id']}", "icon": "agents", "tint": "#e0855f", "title": session["project"],
                "sub": session["action"], "right": clock(time.time() - session["since"]), "module": "agents"}
    m = hub.media.current
    if m["is_playing"] and "music" not in off:
        return {"key": "media", "icon": "music", "pm": hub.media_art, "tint": hub.media_tint or resolve(None),
                "title": m["title"], "sub": m["artist"], "bars": True, "module": "music"}
    now = datetime.now()
    if not hub.config.get("clock_at_rest"):
        return {"key": "line", "line": True, "module": None}
    return {"key": "clock", "clock": hub.time_text(now), "date": f"{day_name(now, short=True)} {now.day}", "module": None,
            "quiet": hub.alerts.is_quiet()}


def _w(text, px, weight=BOLD):
    return QFontMetricsF(font(px, weight)).horizontalAdvance(text) if text else 0


NORMAL = font(1).weight()


def size(c):
    if c.get("line"):
        return 96.0, 8.0
    if c.get("alert"):
        text = max(_w(c["title"], 14), _w(c["sub"], 12.5, NORMAL))
        return min(ALERT_MAX, max(230.0, text + 88)), ALERT_HEIGHT if c["sub"] else 54.0
    if "clock" in c:
        return max(MIN_WIDTH, _w(c["clock"], 14) + _w(c["date"], 12.5, NORMAL) + 48 + (20 if c["quiet"] else 0)), HEIGHT
    w = 46 + _w(c["title"], 13) + (_w(c.get("sub"), 12.5, NORMAL) + 8 if c.get("sub") else 0)
    if c.get("level") is not None:
        w += 96
    w += (_w(c.get("right"), 12.5) + 12 if c.get("right") else 0) + (34 if c.get("bars") else 0) + 14
    return max(MIN_WIDTH + 40, min(MAX_WIDTH, w)), HEIGHT


def paint(p, r, c, phase=0.0, amount=.7):
    t = theme()
    left, mid = LEFT, Qt.AlignmentFlag.AlignCenter

    def text(s, box, px, ink, weight=BOLD, flags=left):
        f = font(px, weight)
        p.setFont(f)
        p.setPen(QColor(ink))
        p.drawText(box, flags, QFontMetricsF(f).elidedText(s, Qt.TextElideMode.ElideRight, box.width() + 1))

    if c.get("line"):
        return
    if c.get("alert"):
        s = 38
        paint_tile(p, QRectF(r.left() + 14, r.center().y() - s / 2 - 1, s, s), 11, c["icon"], c["tint"])
        box = QRectF(r.left() + 64, r.top(), r.width() - 82, r.height())
        if c["sub"]:
            text(c["title"], QRectF(box.left(), r.center().y() - 20, box.width(), 20), 14, t["text"])
            text(c["sub"], QRectF(box.left(), r.center().y(), box.width(), 18), 12.5, t["muted"], NORMAL)
        else:
            text(c["title"], box, 14, t["text"])
        return
    if "clock" in c:
        cw, dw = _w(c["clock"], 14), _w(c["date"], 12.5, NORMAL)
        q = 20 if c["quiet"] else 0
        x = r.center().x() - (cw + dw + 9 + q) / 2
        text(c["clock"], QRectF(x, r.top(), cw + 2, r.height()), 14, t["text"])
        text(c["date"], QRectF(x + cw + 9, r.top(), dw + 2, r.height()), 12.5, t["muted"], NORMAL)
        if q:
            icons.draw(p, "moon", t["muted"], x + cw + dw + 16, r.center().y() - 7, 14)
        return
    tile = QRectF(r.left() + 7, r.center().y() - 13, 26, 26)
    if c.get("pm"):
        paint_tile(p, tile, 8, pm=c["pm"])
    else:
        icons.draw(p, c["icon"], QColor(c["tint"]).name(), tile.center().x() - 9, tile.center().y() - 9, 18)
    x, end = r.left() + 42, r.right() - 14
    if c.get("bars"):
        paint_bars(p, QRectF(end - 24, r.center().y() - 9, 24, 18), 4, phase, amount, QColor(c["tint"]))
        end -= 34
    if c.get("right"):
        w = _w(c["right"], 12.5) + 2
        text(c["right"], QRectF(end - w, r.top(), w, r.height()), 12.5, t["muted"], flags=mid)
        end -= w + 12
    if c.get("level") is not None:
        bar_w = 84 if c["title"] else end - x
        bar = QRectF(end - bar_w, r.center().y() - 4, bar_w, 8)
        paint_well(p, bar, 4)
        if c["level"] > .01:
            p.fillPath(rounded(QRectF(bar.left(), bar.top(), max(8, bar.width() * c["level"]), 8), 4), QColor(c["tint"]))
        end -= bar_w + 12
    tw = min(_w(c["title"], 13) + 1, end - x)
    text(c["title"], QRectF(x, r.top(), tw, r.height()), 13, t["text"])
    if c.get("sub") and end - x - tw > 34:
        text(c["sub"], QRectF(x + tw + 8, r.top(), end - x - tw - 8, r.height()), 12.5, t["muted"], NORMAL)


def bubbles(hub):
    """Small companions beside the closed island: weather on the left, alerts or the battery on the right."""
    out = {}
    if not hub.config.get("bubbles"):
        return out
    off = hub.config.get("disabled_modules")
    if hub.weather.data and "weather" not in off:
        out["left"] = {"module": "weather", "kind": "weather"}
    if hub.alerts.unread and "inbox" not in off:
        out["right"] = {"module": "inbox", "kind": "count"}
    elif hub.system.stats.get("battery_percent") is not None and "system" not in off:
        out["right"] = {"module": "system", "kind": "battery"}
    elif hub.bluetooth.lowest() and "devices" not in off:
        out["right"] = {"module": "devices", "kind": "device"}
    return out


def paint_bubble(p, r, kind, hub):
    t, mid = theme(), Qt.AlignmentFlag.AlignCenter
    p.setPen(QColor(t["text"]))
    if kind == "weather":
        from services.weather_service import describe
        d = hub.weather.data
        pm = icons.weather(describe(d["code"], d["day"])[1], 20)
        p.drawPixmap(QRectF(r.center().x() - 10, r.top() + 3, 20, 20), pm, QRectF(pm.rect()))
        p.setFont(font(11, BOLD))
        p.drawText(QRectF(r.left(), r.top() + 21, r.width() + 3, 14), mid, f"{d['temp']:.0f}°")
    elif kind == "count":
        icons.draw(p, "bell", t["accent"], r.center().x() - 9, r.center().y() - 9, 18)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(t["danger"]))
        p.drawEllipse(QRectF(r.right() - 15, r.top() + 5, 9, 9))
    else:
        s, d = hub.system.stats, hub.bluetooth.lowest() if kind == "device" else None
        if kind == "device" and not d:
            return
        pct, plugged = (d["battery"], False) if d else (s["battery_percent"], s["battery_plugged"])
        ring = r.adjusted(5, 5, -5, -5)
        ink = t["danger"] if pct <= 20 and not plugged else t["success"]
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(t["well"]), 3))
        p.drawEllipse(ring)
        p.setPen(QPen(QColor(ink), 3, cap=Qt.PenCapStyle.RoundCap))
        p.drawArc(ring, 90 * 16, -int(pct / 100 * 360 * 16))
        if d:
            icons.draw(p, d["kind"], t["text"], r.center().x() - 7, r.center().y() - 7, 14)
        elif plugged:
            icons.draw(p, "charging", ink, r.center().x() - 7, r.center().y() - 7, 14)
        else:
            p.setPen(QColor(t["text"]))
            p.setFont(font(11, BOLD))
            p.drawText(r, mid, str(pct))
