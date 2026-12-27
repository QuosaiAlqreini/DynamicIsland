"""Events from iCal links (Google, Outlook and iCloud all offer one)."""
import re
import time
from datetime import date, datetime, timedelta

import requests
from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from config import ConfigManager
from i18n import tr
from services import tasks

try:
    import icalendar
    import recurring_ical_events
    HAS_ICAL = True
except ImportError:
    HAS_ICAL = False

_CALL = re.compile(r"https://(?:[\w-]+\.)*(?:meet\.google\.com|zoom\.us|teams\.microsoft\.com|teams\.live\.com|"
                   r"webex\.com|whereby\.com)/[^\s\"'<>\\)]+")


def events_between(ics, start, end):
    """Events of an iCal file with repeats worked out, as local times."""
    out = []
    for e in recurring_ical_events.of(icalendar.Calendar.from_ical(ics)).between(start, end):
        if str(e.get("STATUS", "")).upper() == "CANCELLED":
            continue
        a = e["DTSTART"].dt
        b = e["DTEND"].dt if "DTEND" in e else a
        all_day = not isinstance(a, datetime)
        if all_day:
            a = datetime.combine(a, datetime.min.time())
            b = datetime.combine(b, datetime.min.time()) if isinstance(b, date) else a
        a, b = a.astimezone(), b.astimezone()
        text = " ".join(str(e.get(k, "")) for k in ("X-GOOGLE-CONFERENCE", "URL", "LOCATION", "DESCRIPTION"))
        call = _CALL.search(text)
        out.append({"title": str(e.get("SUMMARY", "Event")), "start": a, "end": b, "all_day": all_day,
                    "location": str(e.get("LOCATION", "")), "call": call.group(0) if call else None})
    return sorted(out, key=lambda x: (x["start"], x["title"]))


class CalendarService(QObject):
    changed = pyqtSignal()

    def __init__(self, alerts):
        super().__init__()
        self.alerts, self.config = alerts, ConfigManager()
        self.events, self.error = [], ""
        self._told = set()
        self.fetcher, self.watcher = QTimer(self), QTimer(self)
        self.fetcher.timeout.connect(self.refresh)
        self.watcher.timeout.connect(self._watch)

    def start(self):
        self.refresh()
        self.fetcher.start(10 * 60 * 1000)
        self.watcher.start(20 * 1000)

    def set_urls(self, urls):
        self.config.set("calendar_urls", urls)
        self.refresh()

    def refresh(self):
        urls = list(self.config.get("calendar_urls"))
        if not urls:
            self.events, self.error = [], ""
            return self.changed.emit()
        if not HAS_ICAL:
            self.error = tr("Run pip install -r requirements.txt to read calendars")
            return self.changed.emit()

        def work():
            now, found, bad = datetime.now().astimezone(), [], 0
            for url in urls:
                try:
                    r = requests.get(re.sub(r"^webcal://", "https://", url), timeout=20)
                    r.raise_for_status()
                    found += events_between(r.content, now - timedelta(days=31), now + timedelta(days=62))
                except (requests.RequestException, ValueError, KeyError) as e:
                    print(f"Calendar: {type(e).__name__}")  # the link itself is private
                    bad += 1
            return found, bad

        def done(result):
            found, bad = result
            if found or not bad:
                self.events = sorted(found, key=lambda x: x["start"])
            self.error = f"{bad} calendar link{'s' if bad > 1 else ''} could not be read" if bad else ""
            self.changed.emit()
        tasks.run(work, done)

    def on_day(self, day):
        def covers(e):
            last = e["end"] - timedelta(seconds=1) if e["end"] > e["start"] else e["start"]
            return e["start"].date() <= day <= last.date()
        return [e for e in self.events if covers(e)]

    def next_event(self):
        now = datetime.now().astimezone()
        return next((e for e in self.events if not e["all_day"] and e["end"] > now), None)

    def _watch(self):
        now = datetime.now().astimezone()
        for e in self.events:
            key = (e["title"], e["start"])
            left = (e["start"] - now).total_seconds()
            if not e["all_day"] and 0 < left <= 600 and key not in self._told:
                self._told.add(key)
                self.alerts.push(e["title"], tr("Starts in {n} min", n=max(1, round(left / 60))), "calendar", None, "calendar",
                                 e["call"], duration=10)
        if len(self._told) > 200:
            self._told = {k for k in self._told if k[1].timestamp() > time.time() - 86400}
