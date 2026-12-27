from datetime import datetime

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QStackedLayout, QVBoxLayout, QWidget

from i18n import day_name, tr
from modules.base import Module
from services import tasks
from services.weather_service import describe, search_places
from styles import theme
from ui import icons
from ui.widgets import BOLD, Button, Card, Field, Segmented, clear_layout, empty_state, font, label, painter


class Forecast(Card):
    """Columns of time, picture, temperature and chance of rain."""

    def __init__(self):
        super().__init__(radius=18)
        self.cells = []

    def set_cells(self, cells):
        self.cells = cells
        self.update()

    def paintEvent(self, e):
        super().paintEvent(e)
        if not self.cells:
            return
        t, p = theme(), painter(self)
        step = (self.width() - 16) / len(self.cells)
        mid = Qt.AlignmentFlag.AlignCenter
        for i, (top, pic, main, sub, rain) in enumerate(self.cells):
            x = 8 + i * step
            p.setFont(font(12))
            p.setPen(QColor(t["muted"]))
            p.drawText(QRectF(x, 9, step, 16), mid, top)
            pm = icons.weather(pic, 28)
            p.drawPixmap(QRectF(x + step / 2 - 14, 28, 28, 28), pm, QRectF(pm.rect()))
            p.setFont(font(14, BOLD))
            p.setPen(QColor(t["text"]))
            p.drawText(QRectF(x, 59, step, 18), mid, main)
            p.setFont(font(11.5))
            wet = rain >= 20
            p.setPen(QColor(t["accent"] if wet else t["muted"]))
            p.drawText(QRectF(x, 77, step, 16), mid, f"{rain}%" if wet else sub)


class WeatherModule(Module):
    id, title, icon = "weather", "Weather", "weather"
    HEIGHT = 140

    def __init__(self, hub):
        super().__init__(hub)
        self.service = hub.weather
        self.searching = False
        self.stack = QStackedLayout()
        self.box.addLayout(self.stack)

        page = QWidget()
        row = QHBoxLayout(page)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(18)
        left = QVBoxLayout()
        left.setSpacing(2)
        now = QHBoxLayout()
        now.setSpacing(10)
        self.picture = QLabel()
        self.temp = label("", "display")
        now.addWidget(self.picture)
        now.addWidget(self.temp)
        now.addStretch()
        left.addLayout(now)
        self.words = label("", "strong")
        self.range = label("", "small")
        self.place = Button("", "location", kind="ghost", icon_size=14, tip=tr("Change place"))
        self.place.clicked.connect(self._search)
        left.addWidget(self.words)
        left.addWidget(self.range)
        left.addWidget(self.place, 0, Qt.AlignmentFlag.AlignLeft)
        left.addStretch()
        row.addLayout(left, 4)
        right = QVBoxLayout()
        right.setSpacing(8)
        self.mode = Segmented([tr("Hours"), tr("7 days")])
        self.mode.changed.connect(lambda _: self.refresh())
        right.addWidget(self.mode, 0, Qt.AlignmentFlag.AlignRight)
        self.forecast = Forecast()
        right.addWidget(self.forecast, 1)
        row.addLayout(right, 9)

        find = QWidget()
        box = QVBoxLayout(find)
        box.setContentsMargins(0, 0, 0, 0)
        self.field = Field(tr("Search for your city"), "search")
        self.field.submitted.connect(self._lookup)
        self.status = label(tr("Pick a place to see its weather. No account needed."), "small", wrap=True)
        self.results = QVBoxLayout()
        self.results.setSpacing(6)
        box.addWidget(self.field)
        box.addWidget(self.status)
        box.addLayout(self.results)
        box.addStretch()

        self.message = QWidget()
        self.message_box = QVBoxLayout(self.message)
        self.message_box.setContentsMargins(0, 0, 0, 0)
        for w in (page, find, self.message):
            self.stack.addWidget(w)
        self.service.changed.connect(self.refresh)
        self.refresh()

    def tint(self):
        d = self.service.data
        pic = describe(d["code"], d["day"])[1] if d else "cloud"
        return {"sun": "#ffb03a", "partly": "#ffb03a", "moon": "#8f8ae0", "partly-night": "#8f8ae0", "rain": "#4d9cf0",
                "storm": "#8a7bd8", "snow": "#a8d4f5"}.get(pic, "#8fa3bf")

    def content_height(self):
        return max(self.HEIGHT, 82 + self.results.count() * 42) if self.stack.currentIndex() == 1 else self.HEIGHT

    def closed(self):
        self.searching = False
        self.refresh()

    def _search(self):
        self.searching = True
        self.refresh()
        self.field.edit.setFocus()

    def _lookup(self, text):
        if text.strip():
            self.status.setText(tr("Searching…"))
            tasks.run(lambda: search_places(text.strip()), self._found,
                      lambda e: self.status.setText(tr("Could not reach the weather service. Check your connection.")))

    def _found(self, places):
        clear_layout(self.results)
        self.status.setText(tr("Pick a place") if places else tr("No place has that name. Try the nearest city."))
        for p in places[:5]:
            b = Button(f"{p['name']}, {p['region']}" if p["region"] else p["name"], "location", icon_size=14)
            b.clicked.connect(lambda _=False, p=p: self._pick(p))
            self.results.addWidget(b, 0, Qt.AlignmentFlag.AlignLeft)
        self.height_changed.emit()

    def _pick(self, p):
        clear_layout(self.results)
        self.searching = False
        self.service.set_place(p)

    def refresh(self):
        d, place = self.service.data, self.config.get("weather_place")
        if not place or self.searching:
            self.stack.setCurrentIndex(1)
        elif not d:
            clear_layout(self.message_box)
            failed = self.service.error
            self.message_box.addWidget(empty_state(
                "weather", failed or tr("Loading the weather"), tr("Check your connection, then try again.") if failed else
                place["name"], tr("Try again") if failed else None, self.service.refresh))
            self.stack.setCurrentIndex(2)
        else:
            self.stack.setCurrentIndex(0)
            words, pic = describe(d["code"], d["day"])
            self.picture.setPixmap(icons.weather(pic, 52))
            self.temp.setText(f"{d['temp']:.0f}°")
            self.words.setText(words)
            today = d["days"][0]
            self.range.setText(tr("{high}° / {low}°, feels {feels}°", high=f"{today['max']:.0f}",
                                  low=f"{today['min']:.0f}", feels=f"{d['feels']:.0f}"))
            self.place.setText(place["name"])
            self.place.updateGeometry()
            if self.mode.index == 0:
                fmt = "%H:%M" if self.config.get("clock_24h") else "%I %p"
                self.forecast.set_cells([(datetime.fromisoformat(h["time"]).strftime(fmt).removeprefix("" if ":" in fmt else "0"),
                                          describe(h["code"], h["day"])[1], f"{h['temp']:.0f}°", "", h["rain"])
                                         for h in d["hours"][1:7]])
            else:
                self.forecast.set_cells([(day_name(datetime.fromisoformat(x["date"]), short=True), describe(x["code"])[1],
                                          f"{x['max']:.0f}°", f"{x['min']:.0f}°", x["rain"]) for x in d["days"]])
        self.height_changed.emit()
        self.state_changed.emit()
