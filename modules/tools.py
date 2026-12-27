from PyQt6.QtWidgets import QGridLayout, QHBoxLayout

from i18n import tr
from modules.base import Module
from services import windows_shell
from ui.widgets import Button, Level, label


class ToolsModule(Module):
    id, title, icon = "tools", "Tools", "tools"
    HEIGHT = 152

    def __init__(self, hub):
        super().__init__(hub)
        row = QHBoxLayout()
        row.setSpacing(12)
        self.mute = Button(icon="volume", tip=tr("Mute"), size=38, round_=True)
        self.mute.clicked.connect(hub.audio.toggle_mute)
        self.slider = Level(interactive=True, thickness=12, name=tr("Volume"))
        self.slider.moved.connect(hub.audio.set_level)
        self.pct = label("", "strong")
        self.pct.setFixedWidth(42)
        row.addWidget(self.mute)
        row.addWidget(self.slider, 1)
        row.addWidget(self.pct)
        self.box.addLayout(row)
        grid = QGridLayout()
        grid.setSpacing(8)
        tools = [
            (tr("Snip"), "scissors", tr("Take a screenshot"), lambda: windows_shell.launch("ms-screenclip:")),
            (tr("Find on screen"), "search", tr("Find any text on your screen"), hub.find_requested.emit),
            (tr("Terminal"), "terminal", tr("Open PowerShell"), lambda: windows_shell.launch("powershell.exe")),
            (tr("Task Manager"), "system", tr("Open Task Manager"), lambda: windows_shell.launch("taskmgr.exe")),
            (tr("Calculator"), "calculator", tr("Open Calculator"), lambda: windows_shell.launch("calc.exe")),
        ]
        for i, (text, icon, tip, fn) in enumerate(tools):
            b = Button(text, icon, tip=tip, icon_size=16)
            b.setFixedHeight(46)
            b.clicked.connect(lambda _=False, f=fn: f())
            grid.addWidget(b, i // 3, i % 3)
        self.focus = Button(tr("Focus mode"), "moon", tip=tr("Hold alerts until you turn this off"), icon_size=16)
        self.focus.setCheckable(True)
        self.focus.setFixedHeight(46)
        self.focus.clicked.connect(hub.alerts.set_focus_mode)
        grid.addWidget(self.focus, 1, 2)
        self.box.addLayout(grid)
        hub.audio.volume_changed.connect(self._volume)
        hub.alerts.changed.connect(lambda: self.focus.setChecked(bool(self.config.get("focus_mode"))))
        self.focus.setChecked(bool(self.config.get("focus_mode")))
        self._volume(hub.audio.level, hub.audio.muted, False)

    def _volume(self, level, muted, _external):
        self.mute.set_icon("mute" if muted or level < .005 else "volume")
        self.slider.set_value(0 if muted else level)
        self.pct.setText(tr("Off") if not self.hub.audio.available else tr("Muted") if muted else f"{level * 100:.0f}%")
        self.slider.setEnabled(self.hub.audio.available)
        self.mute.setEnabled(self.hub.audio.available)
