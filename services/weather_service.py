"""Weather from Open-Meteo. Needs no account; it only ever gets the place you picked."""
import time
from datetime import datetime

import requests
from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from config import ConfigManager
from i18n import tr
from services import tasks

RAIN_AT = 60  # percent


def describe(code, day=True):
    """A WMO weather code as (words, picture)."""
    if code == 0:
        return tr("Clear sky"), "sun" if day else "moon"
    if code in (1, 2):
        return (tr("Mostly clear") if code == 1 else tr("Partly cloudy")), "partly" if day else "partly-night"
    if code == 3:
        return tr("Cloudy"), "cloud"
    if code in (45, 48):
        return tr("Fog"), "fog"
    if 51 <= code <= 57:
        return tr("Drizzle"), "rain"
    if 71 <= code <= 77 or code in (85, 86):
        return tr("Snow"), "snow"
    if code >= 95:
        return tr("Thunderstorm"), "storm"
    if 61 <= code <= 82:
        return (tr("Showers") if code >= 80 else tr("Rain")), "rain"
    return tr("Cloudy"), "cloud"


def search_places(query):
    r = requests.get("https://geocoding-api.open-meteo.com/v1/search", params={"name": query, "count": 6}, timeout=10)
    r.raise_for_status()
    return [{"name": p["name"], "region": ", ".join(x for x in (p.get("admin1"), p.get("country")) if x),
             "lat": p["latitude"], "lon": p["longitude"]} for p in r.json().get("results", [])]


def shape(raw):
    """The API answer, cut down to what the panel shows."""
    cur, h, d = raw["current"], raw["hourly"], raw["daily"]
    now = cur["time"][:13]
    start = next((i for i, t in enumerate(h["time"]) if t[:13] >= now), 0)
    hours = [{"time": h["time"][i], "temp": h["temperature_2m"][i], "rain": h["precipitation_probability"][i] or 0,
              "code": h["weather_code"][i], "day": bool(h["is_day"][i])}
             for i in range(start, min(start + 12, len(h["time"])))]
    days = [{"date": d["time"][i], "max": d["temperature_2m_max"][i], "min": d["temperature_2m_min"][i],
             "rain": d["precipitation_probability_max"][i] or 0, "code": d["weather_code"][i]}
            for i in range(len(d["time"]))]
    return {"temp": cur["temperature_2m"], "feels": cur["apparent_temperature"], "code": cur["weather_code"],
            "day": bool(cur["is_day"]), "hours": hours, "days": days}


def upcoming_rain(data):
    """The first hour within the next two where rain is likely, unless it already rains."""
    if describe(data["code"])[1] in ("rain", "storm"):
        return None
    return next((x for x in data["hours"][:3] if x["rain"] >= RAIN_AT), None)


class WeatherService(QObject):
    changed = pyqtSignal()

    def __init__(self, alerts):
        super().__init__()
        self.alerts, self.config = alerts, ConfigManager()
        self.data, self.error, self.loading = None, "", False
        self._warned = 0.0
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)

    def start(self):
        self.refresh()
        self.timer.start(15 * 60 * 1000)

    def set_place(self, place):
        self.config.set("weather_place", place)
        self.data = None
        self.refresh()

    def refresh(self):
        place = self.config.get("weather_place")
        if not place:
            self.data = None
            return self.changed.emit()
        self.loading = True
        self.changed.emit()
        unit = "fahrenheit" if self.config.get("weather_fahrenheit") else "celsius"

        def work():
            r = requests.get("https://api.open-meteo.com/v1/forecast", timeout=12, params={
                "latitude": place["lat"], "longitude": place["lon"], "timezone": "auto", "forecast_days": 7,
                "temperature_unit": unit, "current": "temperature_2m,apparent_temperature,weather_code,is_day",
                "hourly": "temperature_2m,precipitation_probability,weather_code,is_day",
                "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max"})
            r.raise_for_status()
            return shape(r.json())

        def done(data):
            if place == self.config.get("weather_place"):
                self.publish(data)
        tasks.run(work, done, self._failed)

    def _failed(self, e):
        self.loading, self.error = False, tr("Could not reach the weather service")
        print(f"Weather: {e}")
        self.changed.emit()

    def publish(self, data):
        self.data, self.error, self.loading = data, "", False
        self.changed.emit()
        rain = upcoming_rain(data)
        if rain and self.config.get("weather_rain_alerts") and time.time() - self._warned > 4 * 3600:
            self._warned = time.time()
            at = datetime.fromisoformat(rain["time"]).strftime("%H:%M")
            self.alerts.push(tr("Rain likely around {time}", time=at), tr("{n}% in {place}", n=rain["rain"], place=self.config.get("weather_place")["name"]),
                             "drop", "#55aefc", "weather")
