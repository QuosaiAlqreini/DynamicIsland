"""Live activities, and the inbox that keeps past alerts."""
import time

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QHBoxLayout, QVBoxLayout

from i18n import tr
from modules.base import Module
from services import windows_shell
from services.local_api import PORT
from styles import theme
from ui.widgets import Button, Card, Elided, Level, Scroll, Tile, ago, empty_state, label


def alert_color(value):
    return theme().get(value, value) if value else None


class ActivitiesModule(Module):
    id, title, icon = "activities", "Live activities", "sync"

    def __init__(self, hub):
        super().__init__(hub)
        self.list = Scroll()
        self.box.addWidget(self.list)
        self.cards, self._ids = {}, None
        hub.activities.changed.connect(self.refresh)
        self.refresh()

    def busy(self):
        return bool(self.hub.activities.items)

    def content_height(self):
        n = len(self.hub.activities.items)
        return min(260, n * 74) if n else 170

    def refresh(self):
        items = self.hub.activities.ordered()
        ids = [(a["id"], a["progress"] is None, a["icon"], a["color"]) for a in items]
        if ids != self._ids or not items:
            self._ids, self.cards = ids, {}
            self.list.clear()
            for a in items:
                self.list.box.addWidget(self._card(a))
            if not items:
                self.list.box.addWidget(empty_state(
                    "sync", tr("Nothing in progress"), tr(
                        "Scripts and builds can show their progress here. Send a POST to {address} (the README has examples).",
                        address=f"127.0.0.1:{PORT}/activity"), tr("Try it"), self._sample))
            else:
                self.list.box.addStretch()
        for a in items:
            title, sub, bar, pct = self.cards[a["id"]]
            title.setText(a["title"] or tr("In progress"))
            sub.setText(a["subtitle"])
            sub.setVisible(bool(a["subtitle"]))
            if bar:
                bar.set_value(a["progress"])
                pct.setText(f"{a['progress'] * 100:.0f}%")
        self.height_changed.emit()
        self.state_changed.emit()

    def _card(self, a):
        tint = alert_color(a["color"])
        card = Card(horizontal=True, spacing=12, margins=(12, 9, 12, 9), clickable=bool(a["action"]))
        card.clicked.connect(lambda: windows_shell.open_url(a["action"]))
        card.setFixedHeight(66)
        card.box.addWidget(Tile(a["icon"], 38, tint))
        col = QVBoxLayout()
        col.setSpacing(2)
        top = QHBoxLayout()
        title, sub, pct, bar = Elided(role="strong"), Elided(role="small"), label("", "small"), None
        top.addWidget(title, 1)
        top.addWidget(pct)
        col.addLayout(top)
        col.addWidget(sub)
        if a["progress"] is not None:
            bar = Level(tint=tint, thickness=7)
            col.addWidget(bar)
        card.box.addLayout(col, 1)
        x = Button(icon="close", tip=tr("Remove"), kind="ghost", size=28, icon_size=13)
        x.clicked.connect(lambda: self.hub.activities.remove(a["id"]))
        card.box.addWidget(x)
        self.cards[a["id"]] = (title, sub, bar, pct)
        return card

    def _sample(self):
        from services.activities import parse
        self.hub.activities.upsert(parse({"id": "sample", "title": tr("Sample build"), "subtitle": tr("Goes away in 15 seconds"),
                                          "icon": "code", "progress": .4, "duration": 15}))


class InboxModule(Module):
    id, title, icon = "inbox", "Alerts", "bell"

    def __init__(self, hub):
        super().__init__(hub)
        head = QHBoxLayout()
        self.count = label("", "small")
        clear = Button(tr("Clear"), kind="ghost")
        clear.clicked.connect(hub.alerts.clear)
        self.focus = Button(tr("Focus mode"), "moon", icon_size=15, tip=tr("Hold alerts until you turn this off"))
        self.focus.setCheckable(True)
        self.focus.clicked.connect(hub.alerts.set_focus_mode)
        head.addWidget(self.count)
        head.addStretch()
        head.addWidget(self.focus)
        head.addWidget(clear)
        self.box.addLayout(head)
        self.list = Scroll(spacing=6)
        self.box.addWidget(self.list, 1)
        hub.alerts.changed.connect(self.refresh)
        self.refresh()

    def busy(self):
        return self.hub.alerts.unread > 0

    def content_height(self):
        n = len(self.hub.alerts.history)
        return min(290, 46 + n * 62) if n else 190

    def opened(self):
        self.refresh()
        self.hub.alerts.mark_read()

    def refresh(self):
        a = self.hub.alerts
        self.focus.setChecked(bool(self.config.get("focus_mode")))
        self.count.setText(tr("Quiet: alerts wait until later") if a.is_quiet() else
                           tr("{n} recent", n=len(a.history)) if a.history else "")
        self.list.clear()
        for x in a.history:
            card = Card(horizontal=True, spacing=12, margins=(11, 7, 14, 7), clickable=True, radius=14)
            card.setFixedHeight(56)
            card.clicked.connect(lambda x=x: self.hub.open_alert(x))
            card.box.addWidget(Tile(x["icon"], 34, alert_color(x["color"])))
            col = QVBoxLayout()
            col.setSpacing(0)
            col.addWidget(Elided(x["title"], "strong"))
            if x["subtitle"]:
                col.addWidget(Elided(x["subtitle"], "small"))
            card.box.addLayout(col, 1)
            card.box.addWidget(label(ago(time.time() - x["time"]), "small"), 0, Qt.AlignmentFlag.AlignVCenter)
            self.list.box.addWidget(card)
        if a.history:
            self.list.box.addStretch()
        else:
            self.list.box.addWidget(empty_state("bell", tr("No alerts yet"), tr(
                "Finished agents, rain, new pull requests and messages from your scripts are kept here.")))
        self.height_changed.emit()
        self.state_changed.emit()
