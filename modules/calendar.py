from datetime import date, datetime, timedelta

from PyQt6.QtCore import QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QBoxLayout, QHBoxLayout, QVBoxLayout, QWidget

from i18n import day_letter, day_name, month_name, rtl, tr
from modules.base import Module
from services import windows_shell
from styles import theme
from ui.widgets import BOLD, Button, Elided, font, label, paint_raised, painter


def distance(day, today):
    n = (day - today).days
    if n == 0:
        return tr("Today")
    if abs(n) == 1:
        return tr("Tomorrow") if n > 0 else tr("Yesterday")
    return tr("In {n} days", n=n) if n > 0 else tr("{n} days ago", n=-n)


class Month(QWidget):
    picked = pyqtSignal(object)

    def __init__(self, service):
        super().__init__()
        self.service = service
        self.first = date.today().replace(day=1)
        self.selected = date.today()
        self.setMinimumSize(270, 170)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def step(self, n):
        m = self.first.month - 1 + n
        self.first = date(self.first.year + m // 12, m % 12 + 1, 1)
        self.update()

    def _start(self):
        return self.first - timedelta(days=self.first.weekday())

    def _cell(self):
        return self.width() / 7, (self.height() - 20) / 6

    def mousePressEvent(self, e):
        w, h = self._cell()
        row, col = int((e.position().y() - 20) // h), int(e.position().x() // w)
        if row >= 0:
            self.selected = self._start() + timedelta(days=min(5, row) * 7 + min(6, col))
            self.picked.emit(self.selected)
            self.update()

    def wheelEvent(self, e):
        self.step(-1 if e.angleDelta().y() > 0 else 1)
        self.picked.emit(self.selected)
        e.accept()

    def paintEvent(self, e):
        t, p, today = theme(), painter(self), date.today()
        w, h = self._cell()
        mid = Qt.AlignmentFlag.AlignCenter
        p.setFont(font(11.5, BOLD))
        p.setPen(QColor(t["faint"]))
        for i in range(7):
            p.drawText(QRectF(i * w, 0, w, 18), mid, day_letter(i))
        busy = set()
        for ev in self.service.events:
            busy.add(ev["start"].date())
        for n in range(42):
            d = self._start() + timedelta(days=n)
            r = QRectF(n % 7 * w, 20 + n // 7 * h, w, h)
            pill = QRectF(r.center().x() - 16, r.center().y() - 11.5, 32, 22)
            ink = t["text"] if d.month == self.first.month else t["faint"]
            if d == today:
                a = QColor(t["accent"])
                paint_raised(p, pill, 9, a.lighter(110), a.darker(110))
                ink = t["on_accent"]
            elif d == self.selected:
                paint_raised(p, pill, 9, t["card_hi"], t["card_lo"])
            p.setPen(QColor(ink))
            p.setFont(font(12.5, BOLD if d == today else font(1).weight()))
            p.drawText(pill, mid, str(d.day))
            if d in busy and d != today:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(t["accent"]))
                p.drawEllipse(QRectF(pill.right() - 6, pill.top() + 2, 4, 4))


class CalendarModule(Module):
    id, title, icon = "calendar", "Clock & calendar", "calendar"
    HEIGHT = 208

    def __init__(self, hub):
        super().__init__(hub)
        self.call = None
        row = QHBoxLayout()
        row.setSpacing(24)
        self.box.addLayout(row)
        left = QVBoxLayout()
        left.setSpacing(0)
        self.time = label("", "display")
        self.day = label("", "strong")
        self.note = label("", "small")
        self.event = Elided(role="strong")
        self.when = Elided(role="small")
        self.join = Button(tr("Join the call"), "video", kind="accent", icon_size=16)
        self.join.clicked.connect(lambda: windows_shell.open_url(self.call))
        self.connect = Button(tr("Add a calendar"), "plus", kind="ghost", icon_size=14)
        self.connect.clicked.connect(lambda: hub.settings_requested.emit("modules"))
        for w in (self.time, self.day, self.note):
            left.addWidget(w)
        left.addStretch()
        for w in (self.event, self.when):
            left.addWidget(w)
        left.addSpacing(6)
        left.addWidget(self.join, 0, Qt.AlignmentFlag.AlignLeft)
        left.addWidget(self.connect, 0, Qt.AlignmentFlag.AlignLeft)
        row.addLayout(left, 1)

        right = QVBoxLayout()
        right.setSpacing(4)
        head = QHBoxLayout()
        self.month_name = label("", "strong")
        head.addWidget(self.month_name)
        head.addStretch()
        self.month = Month(hub.calendar)
        steps = QHBoxLayout()
        if rtl():
            steps.setDirection(QBoxLayout.Direction.RightToLeft)  # the days below run from left to right
        head.addLayout(steps)
        for icon, n, tip in (("left", -1, tr("Previous month")), ("right", 1, tr("Next month"))):
            b = Button(icon=icon, tip=tip, size=28, kind="ghost", icon_size=15)
            b.clicked.connect(lambda _=False, n=n: (self.month.step(n), self.refresh()))
            steps.addWidget(b)
        right.addLayout(head)
        right.addWidget(self.month, 1)
        row.addLayout(right, 1)

        self.month.picked.connect(lambda _: self.refresh())
        hub.calendar.changed.connect(self.refresh)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.refresh()

    def busy(self):
        e = self.hub.calendar.next_event()
        return bool(e) and (e["start"] - datetime.now().astimezone()).total_seconds() < 1800

    def opened(self):
        self.month.selected, self.month.first = date.today(), date.today().replace(day=1)
        self.refresh()
        self.timer.start(1000)

    def closed(self):
        self.timer.stop()

    def refresh(self):
        now, sel = datetime.now(), self.month.selected
        self.time.setText(self.hub.time_text(now))
        self.day.setText(tr("{weekday}, {month} {day}", weekday=day_name(sel), month=month_name(sel), day=sel.day))
        self.note.setText(tr("Week {n}", n=sel.isocalendar().week) + "  ·  " + distance(sel, now.date()))
        self.month_name.setText(f"{month_name(self.month.first)} {self.month.first.year}")
        cal = self.hub.calendar
        if sel == now.date():
            e = cal.next_event()
        else:
            e = next(iter(cal.on_day(sel)), None)
        linked = bool(self.config.get("calendar_urls"))
        self.event.setText(e["title"] if e else cal.error or (tr("Nothing planned") if linked else ""))
        self.when.setText(self._when(e, now.date()) if e else "")
        self.call = e["call"] if e else None
        self.join.setVisible(bool(self.call))
        self.connect.setVisible(not linked)
        self.month.update()

    def _when(self, e, today):
        d = e["start"].date()
        name = "" if d == self.month.selected else f"{distance(d, today)}, "
        if e["all_day"]:
            return name + tr("all day")
        return name + tr("{start} to {end}", start=self.hub.time_text(e["start"]), end=self.hub.time_text(e["end"]))
