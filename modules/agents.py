import time

from PyQt6.QtCore import QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QLinearGradient
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from i18n import day_name, tr
from modules.base import Module
from services.agents_service import describe_tool
from styles import theme
from ui import icons
from ui.widgets import (Button, Card, Elided, Level, Scroll, Segmented, ago, clear_layout, clock, empty_state,
                        font, label, paint_well, painter, rounded, set_role)

NAMES = {"claude": "Claude Code", "codex": "Codex"}
STATE = {"waiting": ("warning", "warning"), "working": ("agents", "#e0855f"), "done": ("check", "success"),
         "idle": ("moon", "faint")}


def compact(n):
    for limit, div, unit in ((1e9, 1e9, "B"), (1e6, 1e6, "M"), (1e3, 1e3, "k")):
        if n >= limit:
            v = n / div
            return f"{v:.1f}{unit}" if v < 10 else f"{v:.0f}{unit}"
    return str(int(n))


class DayBars(QWidget):
    def __init__(self):
        super().__init__()
        self.days = []
        self.setMinimumSize(270, 60)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_days(self, days):
        self.days = days
        self.update()

    def paintEvent(self, e):
        if not self.days:
            return
        t, p = theme(), painter(self)
        top = max(max(n for _, n in self.days), 1)
        step = self.width() / len(self.days)
        h = self.height() - 20
        p.setFont(font(11))
        for i, (day, n) in enumerate(self.days):
            today = i == len(self.days) - 1
            slot = QRectF(i * step + (step - 18) / 2, 0, 18, h)
            paint_well(p, slot, 6)
            if n:
                bh = max(6, slot.height() * n / top)
                r = QRectF(slot.left(), slot.bottom() - bh, slot.width(), bh)
                base = QColor("#e0855f")
                g = QLinearGradient(r.topLeft(), r.bottomLeft())
                g.setColorAt(0, base.lighter(118) if today else base.darker(135))
                g.setColorAt(1, base.darker(112) if today else base.darker(170))
                p.fillPath(rounded(r, 6), g)
            p.setPen(QColor(t["text"] if today else t["muted"]))
            p.drawText(QRectF(i * step, h + 3, step, 17), Qt.AlignmentFlag.AlignCenter, day_name(day, short=True))


class SessionRow(QWidget):
    def __init__(self, s, on_open):
        super().__init__()
        self.s, self.on_open = s, on_open
        self.setFixedHeight(40)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(s["cwd"])
        icon, tint = STATE[s["state"]]
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 0, 10, 0)
        row.setSpacing(10)
        mark = QLabel()
        mark.setPixmap(icons.pixmap(icon, theme().get(tint, tint), 17))
        row.addWidget(mark)
        row.addWidget(label(s["project"], "strong"))
        text = s["action"] if s["state"] in ("working", "waiting") else s["prompt"]
        row.addWidget(Elided(text, "warning" if s["state"] == "waiting" else "small"), 1)
        self.time = label("", "small")
        row.addWidget(self.time)
        self.tick()

    def tick(self):
        s = self.s
        live = s["state"] in ("working", "waiting")
        self.time.setText(clock(time.time() - s["since"]) if live else ago(time.time() - s["last"]))

    def enterEvent(self, e):
        self.update()

    def leaveEvent(self, e):
        self.update()

    def mouseReleaseEvent(self, e):
        self.on_open(self.s)

    def paintEvent(self, e):
        if self.underMouse():
            c = QColor("#000" if theme()["light"] else "#fff")
            c.setAlphaF(.07)
            painter(self).fillPath(rounded(QRectF(self.rect()), 11), c)


class PermissionCard(Card):
    def __init__(self, request):
        super().__init__(margins=(16, 12, 14, 12), spacing=8)
        self.tint = theme()["warning"]
        p = request.payload
        args = p.get("tool_input") if isinstance(p.get("tool_input"), dict) else {}
        name = str(p.get("tool_name") or tr("a tool"))
        project = str(p.get("cwd") or "").replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
        tool = name.split("__")[-1]
        self.box.addWidget(label(tr("Claude Code wants to use {tool} in {project}", tool=tool, project=project) if project else
                                 tr("Claude Code wants to use {tool}", tool=tool), "strong"))
        # Show the whole command: nobody should approve something they cannot read.
        detail = args.get("command") or args.get("file_path") or args.get("url") or describe_tool(name, args)
        text = label(str(detail), "code", wrap=True)
        text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        view = Scroll()
        view.box.addWidget(text)
        view.box.addStretch()
        view.setFixedHeight(58)
        self.box.addWidget(view)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch()
        choices = [(tr("Deny"), "plain", "deny"), (tr("Allow"), "accent", "allow")]
        if request.suggestions():
            choices.insert(1, (tr("Always allow"), "plain", "always"))
        for text, kind, answer in choices:
            b = Button(text, kind=kind)
            b.clicked.connect(lambda _=False, a=answer: request.resolve(a))
            row.addWidget(b)
        self.box.addLayout(row)


class AgentsModule(Module):
    id, title, icon = "agents", "AI Agents", "agents"
    TINT = "#e0855f"

    def __init__(self, hub):
        super().__init__(hub)
        self.kind = "claude"
        self.rows, self._key, self._asked = [], None, None
        self.permission_box = QVBoxLayout()
        self.box.addLayout(self.permission_box)

        self.stats = QWidget()
        stats = QHBoxLayout(self.stats)
        stats.setContentsMargins(0, 0, 0, 0)
        stats.setSpacing(18)
        left = QVBoxLayout()
        left.setSpacing(0)
        self.tabs = Segmented(list(NAMES.values()))
        self.tabs.changed.connect(self._pick)
        left.addWidget(self.tabs, 0, Qt.AlignmentFlag.AlignLeft)
        left.addSpacing(8)
        self.total = label("0", "figure")
        self.detail = label("", "small")
        left.addWidget(self.total)
        left.addWidget(self.detail)
        left.addStretch()
        stats.addLayout(left, 5)
        right = QVBoxLayout()
        self.bars = DayBars()
        right.addWidget(self.bars, 1)
        self.limits = []
        self.limit_box = QHBoxLayout()
        self.limit_box.setSpacing(14)
        for _ in range(2):
            w = QWidget()
            col = QVBoxLayout(w)
            col.setContentsMargins(0, 0, 0, 0)
            col.setSpacing(3)
            text, bar = label("", "small"), Level(thickness=7)
            col.addWidget(text)
            col.addWidget(bar)
            self.limits.append((w, text, bar))
            self.limit_box.addWidget(w)
        right.addLayout(self.limit_box)
        stats.addLayout(right, 6)
        self.stats.setFixedHeight(112)
        self.box.addWidget(self.stats)
        self.list = Scroll(spacing=2)
        self.box.addWidget(self.list, 1)

        self.timer = QTimer(self)
        self.timer.timeout.connect(lambda: [r.tick() for r in self.rows])
        hub.agents.changed.connect(self.refresh)
        self.refresh()

    def busy(self):
        return self.hub.agents.current() is not None

    def content_height(self):
        n = max(1, min(4, len(self._sessions())))
        body = 112 + 10 + (n * 42 if self._sessions() else 118)
        return body + (164 if self.hub.agents.permissions else 0)

    def opened(self):
        self.timer.start(1000)
        self.hub.agents.scan()

    def closed(self):
        self.timer.stop()

    def _pick(self, i):
        self.kind = list(NAMES)[i]
        self.refresh()

    def _sessions(self):
        return [s for s in self.hub.agents.sessions if s["kind"] == self.kind][:12]

    def refresh(self):
        a = self.hub.agents
        request = a.permissions[0] if a.permissions else None
        if request is not self._asked:
            self._asked = request
            clear_layout(self.permission_box)
            if request:
                card = PermissionCard(request)
                card.setFixedHeight(154)
                self.permission_box.addWidget(card)
        u = a.usage.get(self.kind)
        if u:
            self.total.setText(tr("{n} tokens today", n=compact(u["today"])))
            self.detail.setText(tr("{n} responses, {tokens} in the last 5h", n=u["responses"],
                                   tokens=compact(u["last_5h"])))
            self.bars.set_days(u["days"])
        self._show_limits(a.limits if self.kind == "codex" else {})
        sessions = self._sessions()
        key = [(s["id"], s["state"], s["action"], s["prompt"], s["since"]) for s in sessions]
        if key != self._key:
            self._key = key
            self.list.clear()
            self.rows = [SessionRow(s, lambda s: self.hub.open_project(s["cwd"])) for s in sessions]
            for r in self.rows:
                self.list.box.addWidget(r)
            if not sessions:
                self.list.box.addWidget(empty_state("agents", tr("No {name} sessions today", name=NAMES[self.kind]),
                                                    tr("They show up here as soon as you start one.")))
            else:
                self.list.box.addStretch()
        else:
            for row, s in zip(self.rows, sessions):
                row.s = s
        self.height_changed.emit()
        self.state_changed.emit()

    def _show_limits(self, limits):
        now = time.time()
        for (w, text, bar), key in zip(self.limits, ("primary", "secondary")):
            item = limits.get(key)
            ok = isinstance(item, dict) and isinstance(item.get("used_percent"), (int, float))
            w.setVisible(ok)
            if not ok:
                continue
            minutes, used = item.get("window_minutes") or 0, item["used_percent"]
            if (item.get("resets_at") or now + 1) < now:
                used = 0
            name = tr("Week") if minutes >= 7 * 1440 else f"{round(minutes / 60)}h" if minutes else tr("Limit")
            text.setText(tr("{name} · {n}% used", name=name, n=f"{used:.0f}"))
            set_role(text, "warning" if used >= 80 else "small")
            bar.tint = theme()["warning"] if used >= 80 else None
            bar.set_value(used / 100)
