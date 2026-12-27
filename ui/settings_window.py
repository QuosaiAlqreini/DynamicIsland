"""Settings. Every change applies right away, so there is no Save button to forget."""
import webbrowser
from datetime import date

from PyQt6.QtCore import QSize, Qt, QTime
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import (QAbstractSpinBox, QDialog, QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit,
                             QStackedWidget, QTimeEdit, QVBoxLayout, QWidget)

from config import APP_VERSION
from i18n import LANGUAGES, Text, day_name, tr
from modules import MODULES
from services import agents_service, windows_shell
from services.ai_service import KEYS, PROVIDERS
from services.local_api import PORT
from services.taskbar_service import WINDHAWK_PRESETS
from styles import RIMS, THEMES, stylesheet, theme
from ui import icons
from ui.widgets import Button, Card, Combo, Field, Scroll, Stepper, Tile, Toggle, clear_layout, label, set_role

KEY_PAGES = {"gemini": "https://aistudio.google.com/app/apikey", "claude": "https://platform.claude.com/settings/keys",
             "openai": "https://platform.openai.com/api-keys", "ollama": "https://ollama.com/download",
             "local": "https://code.claude.com/docs/en/quickstart"}
NOTES = {
    "gemini": "Has a free tier. Create a key in Google AI Studio.",
    "claude": "Uses your Anthropic API key and is billed per use.",
    "openai": "Uses your OpenAI API key and is billed per use.",
    "ollama": "Free and private: the model runs on this PC. Start Ollama and pull a model first.",
    "local": "Uses the Claude Code login on this PC, so no key is needed. It can read files and search the web, not edit.",
}


class SettingsWindow(QDialog):
    PAGES = [("general", "General", "settings"), ("look", "Appearance", "palette"), ("modules", "Modules", "grid"),
             ("ai", "AI", "chat"), ("alerts", "Alerts", "bell"), ("taskbar", "Taskbar", "dock"),
             ("about", "About", "info")]

    def __init__(self, hub, page=""):
        super().__init__()
        self.hub, self.config = hub, hub.config
        self.setWindowTitle(tr("Dynamic Island settings"))
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.resize(820, 640)
        self.setMinimumSize(700, 480)
        row = QHBoxLayout(self)
        row.setContentsMargins(18, 20, 10, 18)
        row.setSpacing(18)
        self.list = QListWidget()
        self.list.setFixedWidth(168)
        self.list.setIconSize(QSize(18, 18))
        self.stack = QStackedWidget()
        self.pages = {}
        for key, title, icon in self.PAGES:
            self.list.addItem(QListWidgetItem(tr(title)))
            scroll = Scroll(spacing=10)
            scroll.box.setContentsMargins(0, 0, 10, 0)
            scroll.box.addWidget(label(tr(title), "figure"))
            self.pages[key] = scroll.box
            getattr(self, f"_{key}")()
            scroll.box.addStretch()
            self.stack.addWidget(scroll)
        row.addWidget(self.list)
        row.addWidget(self.stack, 1)
        self.list.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.list.setCurrentRow(max(0, [k for k, _, _ in self.PAGES].index(page) if page else 0))
        self._restyle()
        hub.look_changed.connect(self._restyle)
        hub.ai.connection_tested.connect(self._tested)

    def _restyle(self):
        self.setStyleSheet(stylesheet())
        for i, (_, _, icon) in enumerate(self.PAGES):
            self.list.item(i).setIcon(icons.icon(icon, theme()["muted"]))
        for w in self.findChildren(QWidget):
            w.update()

    # ------------------------------------------------------------ builders

    def _section(self, page, title=None):
        if title:
            self.pages[page].addSpacing(8)
            self.pages[page].addWidget(label(tr(title), "strong"))
        card = Card(margins=(18, 6, 18, 6), spacing=0)
        self.pages[page].addWidget(card)
        return card

    def _row(self, card, title, note, control=None, stretch=False):
        w = QWidget()
        row = QHBoxLayout(w)
        row.setContentsMargins(0, 9, 0, 9)
        row.setSpacing(16)
        col = QVBoxLayout()
        col.setSpacing(1)
        col.addWidget(label(tr(title)))
        text = label(tr(note), "small", wrap=True)
        text.setVisible(bool(note))
        col.addWidget(text)
        row.addLayout(col, 1)
        if control:
            row.addWidget(control, 1 if stretch else 0, Qt.AlignmentFlag.AlignVCenter)
        card.box.addWidget(w)
        w.note = text
        return w

    def _toggle(self, card, title, note, key, after=None):
        t = Toggle(bool(self.config.get(key)), tr(title))
        t.toggled.connect(lambda on: (self.config.set(key, on), after and after()))
        self._row(card, title, note, t)
        return t

    def _choice(self, card, title, note, options, key, after=None):
        """options: [(value, text)]"""
        c = Combo()
        for value, text in options:
            c.addItem(text, value)
        c.setCurrentIndex(max(0, c.findData(self.config.get(key))))
        c.currentIndexChanged.connect(lambda _: (self.config.set(key, c.currentData()), after and after()))
        self._row(card, title, note, c)
        return c

    def _number(self, card, title, note, key, low, high, step=1, suffix="", after=None):
        s = Stepper(self.config.get(key), low, high, step, tr(suffix), tr(title))
        s.changed.connect(lambda v: (self.config.set(key, v), after and after()))
        self._row(card, title, note, s)

    # ------------------------------------------------------------ pages

    def _general(self):
        look = self.hub.look_changed.emit
        c = self._section("general")
        start = Toggle(windows_shell.autostart_enabled(), tr("Start with Windows"))
        start.toggled.connect(windows_shell.set_autostart)
        self._row(c, tr("Start with Windows"), "", start)
        self._toggle(c, "Open when I point at it", "When off, click the island to open it.", "expand_on_hover")
        self._toggle(c, "Hide during fullscreen apps", "Games, videos and presentations.", "hide_in_fullscreen")
        restart = Button(tr("Restart now"), kind="accent")
        restart.clicked.connect(self.hub.restart_requested.emit)
        before = self.config.get("language")
        self._choice(c, "Language", "", [("", tr("Same as Windows")), *LANGUAGES.items()], "language",
                     lambda: again.setVisible(self.config.get("language") != before))
        again = self._row(c, "The new language shows after a restart", "", restart)
        again.hide()
        self._toggle(c, "24-hour clock", "", "clock_24h", look)
        c = self._section("general", "Where it sits")
        self._choice(c, "Position", "", [("top", tr("Top of the screen")), ("bottom", tr("Above the taskbar"))], "position", look)
        self._choice(c, "Monitor", "", [("", tr("Primary monitor"))] + [
            (s.name(), f"{s.name()} ({s.geometry().width()} × {s.geometry().height()})")
            for s in QGuiApplication.screens()], "monitor", look)
        center = Button(tr("Move to the center"))
        center.clicked.connect(lambda: (self.config.set("x_offset", 0), look()))
        self._row(c, "Drag the island sideways to move it", "", center)
        c = self._section("general", "Keyboard shortcuts")
        self._toggle(c, "Use shortcuts anywhere in Windows", "", "hotkeys_enabled", self._hotkeys)
        for text, name in (("Ask AI", "ask"), ("Find on screen", "find"), ("Hide or show the island", "toggle")):
            self._row(c, text, "", label(windows_shell.Hotkeys.KEYS[name][0][0], "muted"))

    def _hotkeys(self):
        keys = getattr(self.hub, "hotkeys", None)
        if keys:
            keys.register() if self.config.get("hotkeys_enabled") else keys.unregister()

    def _look(self):
        look = self.hub.look_changed.emit
        c = self._section("look")
        self._choice(c, "Theme", "", [(k, tr(v["name"])) for k, v in THEMES.items()], "theme", look)
        self._toggle(c, "Notch", "Hangs from the top edge of the screen instead of floating below it.", "notch_mode", look)
        self._choice(c, "See-through", "How much of the desktop shows behind the island.",
                     [(0, tr("Off")), (10, tr("Subtle")), (22, tr("Medium")), (38, tr("Strong"))], "translucency", look)
        c = self._section("look", "Rim")
        self._choice(c, "Color", "", [(k, tr(v[0])) for k, v in RIMS.items()], "rim", look)
        self._toggle(c, "Glow", "For the colored rims.", "rim_glow", look)
        self._toggle(c, "Moving colors", "For the colored rims.", "rim_animated", look)
        c = self._section("look", "Closed island")
        self._toggle(c, "Clock when nothing is going on", "When off, a thin line is all that stays.", "clock_at_rest", look)
        self._toggle(c, "Side bubbles", "Weather on one side, alerts or the battery on the other.", "bubbles", look)
        c = self._section("look", "Open island")
        self._toggle(c, "Dots instead of tabs", "Turn the mouse wheel to move between modules.", "page_dots", look)

    def _modules(self):
        self.module_card = self._section("modules")
        self._module_rows()
        weather, music = self.hub.weather, self.hub.media
        c = self._section("modules", "Weather")
        self._toggle(c, "Fahrenheit", "", "weather_fahrenheit", weather.refresh)
        self._toggle(c, "Tell me when rain is coming", "Up to two hours ahead.", "weather_rain_alerts")
        c = self._section("modules", "Music")
        self._toggle(c, "Synced lyrics", "Looks up the title and artist you play on lrclib.net.", "lyrics_enabled",
                     lambda: music.media_updated.emit(music.current))
        c = self._section("modules", "Calendar")
        self._row(c, "Calendar links", "Paste the secret iCal link of your calendar. Google, Outlook and iCloud each have "
                  "one in their sharing settings. It is stored only on this PC.")
        add = Field("https://…/basic.ics", "plus")
        self.urls = QVBoxLayout()
        c.box.addLayout(self.urls)
        c.box.addWidget(add)
        c.box.addSpacing(8)
        add.submitted.connect(lambda t: self._add_url(add, t))
        self._url_rows()
        c = self._section("modules", "Water")
        restart = self.hub.hydration.restart
        self._toggle(c, "Remind me to drink", "", "hydration_enabled", restart)
        self._number(c, "Every", "", "hydration_interval_min", 5, 240, 5, " min", restart)
        self._number(c, "Glasses a day", "", "hydration_goal", 1, 16, after=self.hub.hydration.changed.emit)
        self._number(c, "Glass size", "", "hydration_glass_ml", 100, 1000, 50, " ml", self.hub.hydration.changed.emit)
        c = self._section("modules", "Clipboard")
        self._toggle(c, "Remember what I copy", "The last 20 items, in memory only.", "clipboard_enabled", self._clip)
        self._toggle(c, "Show each copy on the island", "", "clipboard_alerts")

    def _clip(self):
        if not self.config.get("clipboard_enabled"):
            self.hub.clipboard.clear()

    def _module_rows(self):
        clear_layout(self.module_card.box)
        order, pinned, off = (list(self.config.get(k)) for k in ("module_order", "pinned_modules", "disabled_modules"))

        def swap(i, j):
            order[i], order[j] = order[j], order[i]
            self.config.set("module_order", order)
            self._module_rows()
            self.hub.modules_changed.emit()

        def flip(key, name, on):
            items = [k for k in self.config.get(key) if k != name] + ([name] if on else [])
            self.config.set(key, items)
            self._module_rows()
            self.hub.modules_changed.emit()

        for i, key in enumerate(order):
            m = MODULES[key]
            w = QWidget()
            row = QHBoxLayout(w)
            row.setContentsMargins(0, 5, 0, 3)
            row.setSpacing(6)
            row.addWidget(Tile(m.icon, 32, theme().get(m.TINT, m.TINT) if m.TINT else None))
            row.addSpacing(6)
            row.addWidget(label(tr(m.title), "muted" if key in off else None), 1)
            for icon, j, tip in (("up", i - 1, tr("Move earlier")), ("down", i + 1, tr("Move later"))):
                b = Button(icon=icon, tip=f"{tip}: {tr(m.title)}", kind="ghost", size=30, icon_size=14)
                b.setEnabled(0 <= j < len(order))
                b.clicked.connect(lambda _=False, i=i, j=j: swap(i, j))
                row.addWidget(b)
            pin = Button(icon="pin", tip=tr("In the tab bar") if key in pinned else tr("Only in the launcher"), kind="ghost",
                         size=30, icon_size=15)
            pin.setCheckable(True)
            pin.setChecked(key in pinned)
            pin.setEnabled(key not in off)
            pin.clicked.connect(lambda on, k=key: flip("pinned_modules", k, on))
            row.addWidget(pin)
            row.addSpacing(6)
            t = Toggle(key not in off, tr(m.title))
            t.toggled.connect(lambda on, k=key: flip("disabled_modules", k, not on))
            row.addWidget(t)
            self.module_card.box.addWidget(w)

    def _add_url(self, field, text):
        text = text.strip()
        if text.startswith(("https://", "webcal://")) and text not in self.config.get("calendar_urls"):
            field.edit.clear()
            self.hub.calendar.set_urls(self.config.get("calendar_urls") + [text])
            self._url_rows()

    def _url_rows(self):
        clear_layout(self.urls)
        for url in self.config.get("calendar_urls"):
            w = QWidget()
            row = QHBoxLayout(w)
            row.setContentsMargins(0, 0, 0, 4)
            row.addWidget(label(url.split("/")[2] + "/…", "muted"), 1)  # the rest of the link is a secret
            b = Button(tr("Remove"), kind="ghost")
            b.clicked.connect(lambda _=False, u=url: (
                self.hub.calendar.set_urls([x for x in self.config.get("calendar_urls") if x != u]), self._url_rows()))
            row.addWidget(b)
            self.urls.addWidget(w)

    def _ai(self):
        c = self._section("ai")
        self._choice(c, "Answers come from", "", [(k, tr(v)) for k, v in PROVIDERS.items()], "ai_provider", self._provider)
        self.provider_note = label("", "small", wrap=True)
        c.box.addWidget(self.provider_note)
        c.box.addSpacing(8)
        self.key = Field("", secret=True)
        self.key.edit.textChanged.connect(self._save_key)
        eye = Button(tr("Show"), kind="ghost")
        eye.setCheckable(True)
        eye.toggled.connect(lambda on: self.key.edit.setEchoMode(
            QLineEdit.EchoMode.Normal if on or self._secret() is None else QLineEdit.EchoMode.Password))
        self.key_box = QWidget()
        row = QHBoxLayout(self.key_box)
        row.setContentsMargins(0, 0, 0, 8)
        row.addWidget(self.key, 1)
        row.addWidget(eye)
        self.eye = eye
        c.box.addWidget(self.key_box)
        self.model = Field(tr("Model"))
        self.model.edit.textChanged.connect(self._save_model)
        self.model_row = self._row(c, tr("Model"), "", self.model, stretch=True)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.test = Button(tr("Test connection"), "check")
        self.test.clicked.connect(self._test)
        self.get_key = Button("")
        self.get_key.clicked.connect(lambda: webbrowser.open(KEY_PAGES[self.config.get("ai_provider")]))
        row.addWidget(self.test)
        row.addWidget(self.get_key)
        row.addStretch()
        c.box.addLayout(row)
        self.result = label("", "small", wrap=True)
        c.box.addSpacing(6)
        c.box.addWidget(self.result)
        c.box.addSpacing(6)
        self._provider()

        c = self._section("ai", "Screen")
        self._toggle(c, "Let the AI see my screen", "Only when you ask, unless the next setting is on.", "ai_vision_enabled")
        self._toggle(c, "Attach my screen to every question", "", "ai_auto_capture_screen")

        c = self._section("ai", "Agents")
        self.hooks = Toggle(agents_service.integration_enabled(), tr("Claude Code integration"))
        self.hooks.clicked.connect(self._integration)
        self.hooks_row = self._row(
            c, tr("Claude Code integration"), "Answer Claude Code's permission requests on the island. Adds hooks to Claude "
            "Code's settings file, after a backup. Restart open sessions afterwards.", self.hooks)
        self._toggle(c, "Tell me when an agent finishes", "", "agent_alerts")

    def _secret(self):
        return KEYS.get(self.config.get("ai_provider"))

    def _provider(self):
        p, key = self.config.get("ai_provider"), self._secret()
        self.provider_note.setText(tr(NOTES[p]))
        self.key_box.setVisible(p != "local")
        self.eye.setVisible(key is not None)
        self.eye.setChecked(False)
        self.key.edit.setEchoMode(QLineEdit.EchoMode.Password if key else QLineEdit.EchoMode.Normal)
        self.key.edit.setPlaceholderText(tr("Paste your API key") if key else tr("Address of Ollama"))
        self.key.edit.setText(self.config.get(key or "ollama_url"))
        self.model_row.setVisible(p != "local")
        if p != "local":
            self.model.edit.setText(self.config.get(f"{p}_model"))
        self.get_key.setText(tr("Get a key") if key else tr("Get Ollama") if p == "ollama" else tr("Get Claude Code"))
        self.get_key.updateGeometry()
        self.result.setText("")

    def _save_key(self, text):
        if self.config.get("ai_provider") != "local":
            self.config.set(self._secret() or "ollama_url", text.strip())

    def _save_model(self, text):
        p = self.config.get("ai_provider")
        if p != "local" and text.strip():
            self.config.set(f"{p}_model", text.strip())

    def _test(self):
        self.test.setEnabled(False)
        set_role(self.result, "small")
        self.result.setText(tr("Testing…"))
        self.hub.ai.test_connection(self.config.get("ai_provider"))

    def _tested(self, ok, message):
        self.test.setEnabled(True)
        set_role(self.result, "success" if ok else "danger")
        self.result.setText(message)

    def _integration(self, on):
        try:
            agents_service.set_integration(on)
            self.hooks_row.note.setText(tr("On. Restart Claude Code sessions that were already open.") if on else
                                        tr("Off. The hooks are gone from Claude Code's settings."))
            if on and not self.config.get("local_api_enabled"):
                self.api_toggle.setChecked(True)
        except (OSError, ValueError) as e:
            self.hooks.setChecked(not on)
            self.hooks_row.note.setText(tr("Nothing was changed. Claude Code's settings file could not be used: {reason}", reason=e))

    def _alerts(self):
        changed = self.hub.alerts.changed.emit
        c = self._section("alerts", None)
        self._toggle(c, "Quiet hours", "Alerts wait, and the latest one shows when quiet hours end.", "quiet_enabled", changed)
        times = QWidget()
        row = QHBoxLayout(times)
        row.setContentsMargins(0, 0, 0, 0)
        for key, name in (("quiet_start", tr("From")), ("quiet_end", tr("To"))):
            e = QTimeEdit(QTime.fromString(self.config.get(key), "HH:mm"))
            e.setLayoutDirection(Qt.LayoutDirection.LeftToRight)  # first, or 22:00 reads 00:22 in Arabic
            e.setDisplayFormat("HH:mm")
            e.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
            e.setFixedWidth(66)
            e.setAlignment(Qt.AlignmentFlag.AlignCenter)
            e.timeChanged.connect(lambda t, k=key: self.config.set(k, t.toString("HH:mm")))
            row.addWidget(label(name, "muted"))
            row.addWidget(e)
        self._row(c, "Hours", "", times)
        days = QWidget()
        row = QHBoxLayout(days)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        for i in range(7):
            b = Button(day_name(date(2024, 1, 1 + i), short=True))  # that Monday was the 1st
            b.setCheckable(True)
            b.setChecked(i in self.config.get("quiet_days"))
            b.toggled.connect(lambda on, i=i: self.config.set(
                "quiet_days", sorted(set(self.config.get("quiet_days")) - {i} | ({i} if on else set()))))
            row.addWidget(b)
        c.box.addWidget(days)
        self._toggle(c, "Let permission requests through", "An agent is waiting on you.", "quiet_allow_permissions")
        c = self._section("alerts", "Tell me about")
        self._toggle(c, "New activity on GitHub", "In the repositories you follow.", "github_alerts")
        self._toggle(c, "Bluetooth devices that connect or disconnect", "", "bluetooth_alerts")
        self._toggle(c, "A Bluetooth device with a low battery", "At 20% and at 10%.", "bluetooth_battery_alerts")
        self._toggle(c, "A CPU or memory that stays full", "Names the app behind it.", "system_alerts")
        c = self._section("alerts", "Scripts")
        self.api_toggle = self._toggle(c, "Local API", tr(
            "Lets scripts on this PC show alerts and progress through {address}. The Claude Code integration needs it.",
            address=f"http://127.0.0.1:{PORT}"),
                                       "local_api_enabled", self._api)
        self.api_status = label("", "danger")
        c.box.addWidget(self.api_status)
        self.api_status.setText(self.hub.api.error)
        self.api_status.setVisible(bool(self.hub.api.error))

    def _api(self):
        self.hub.api.start() if self.config.get("local_api_enabled") else self.hub.api.stop()
        self.api_status.setText(self.hub.api.error)
        self.api_status.setVisible(bool(self.hub.api.error))

    def _taskbar(self):
        c = self._section("taskbar")
        t = Toggle(self.hub.taskbar.is_autohide_enabled(), tr("Hide the Windows taskbar"))
        t.toggled.connect(self.hub.taskbar.set_autohide)
        self._row(c, tr("Hide the Windows taskbar"), "It slides back in when the pointer touches that edge of the screen.", t)
        c = self._section("taskbar", "Windhawk styles")
        combo = Combo(230)
        for k, v in WINDHAWK_PRESETS.items():
            combo.addItem(tr(v["name"].split(" (")[0]), k)
        self._row(c, "Style", "Copy one into the Windows 11 Taskbar Styler mod of Windhawk.", combo)
        code = QPlainTextEdit()
        code.setReadOnly(True)
        code.setFixedHeight(150)
        code.setStyleSheet('font-family: "Cascadia Mono", Consolas, "JetBrains Mono"; font-size: 12px;')
        combo.currentIndexChanged.connect(lambda _: code.setPlainText(WINDHAWK_PRESETS[combo.currentData()]["xaml"]))
        code.setPlainText(WINDHAWK_PRESETS[combo.currentData()]["xaml"])
        c.box.addWidget(code)
        row = QHBoxLayout()
        copy = Button(tr("Copy style"), "copy")
        copy.clicked.connect(lambda: self.hub.copy_text(code.toPlainText()))
        site = Button(tr("Open the mod's page"), kind="ghost")
        site.clicked.connect(lambda: webbrowser.open("https://windhawk.net/mods/windows-11-taskbar-styler"))
        row.addWidget(copy)
        row.addWidget(site)
        row.addStretch()
        c.box.addLayout(row)
        c.box.addSpacing(8)

    def _about(self):
        c = self._section("about")
        self._row(c, Text(f"Dynamic Island for Windows {APP_VERSION}"), "Weather by Open-Meteo. Lyrics by LRCLIB. Many of the "
                  "features are inspired by Windows Dynamic Island by HeyyCzer.")
        self.update_row = self._row(c, "Updates", "", self._update_button())
        self._toggle(c, "Look for updates", "Twice a day, on GitHub.", "update_check")
        self._toggle(c, "Install updates by themselves", "They start the next time you open the island.", "update_auto")
        self.hub.updates.changed.connect(self._updates)
        self._updates()
        row = QHBoxLayout()
        for text, url in ((tr("This project"), "https://github.com/QuosaiAlqreini/DynamicIsland"),
                          (tr("HeyyCzer's island"), "https://github.com/HeyyCzer/windows-island")):
            b = Button(text, kind="ghost")
            b.clicked.connect(lambda _=False, u=url: webbrowser.open(u))
            row.addWidget(b)
        row.addStretch()
        c.box.addLayout(row)

    def _update_button(self):
        self.update_go = Button("")
        self.update_go.clicked.connect(self._update_step)
        return self.update_go

    def _update_step(self):
        u = self.hub.updates
        if u.state == "ready":
            self.hub.restart_requested.emit()
        elif u.state == "available":
            u.install()
        else:
            u.check()

    def _updates(self):
        u = self.hub.updates
        text, button = {
            "idle": ("", tr("Check now")),
            "checking": (tr("Looking for a newer version…"), tr("Check now")),
            "current": (tr("You have the newest version."), tr("Check now")),
            "available": (tr("Version {v} is available", v=u.latest), tr("Install")),
            "installing": (tr("Installing version {v}…", v=u.latest), tr("Install")),
            "ready": (tr("Version {v} is installed.", v=u.latest), tr("Restart now")),
            "error": (u.error, tr("Try again")),
        }[u.state]
        self.update_row.note.setText(text)
        self.update_row.note.setVisible(bool(text))
        set_role(self.update_row.note, "danger" if u.state == "error" else "small")
        self.update_go.setText(button)
        self.update_go.updateGeometry()
        self.update_go.setEnabled(u.state not in ("checking", "installing"))
