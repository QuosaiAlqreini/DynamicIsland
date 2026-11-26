import os
import sys
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QStackedWidget, QMenu
)
from PyQt6.QtCore import (
    Qt, QTimer, QPropertyAnimation, QRect, QEasingCurve, QPoint, QEvent, pyqtSignal,
    QParallelAnimationGroup, QVariantAnimation, QRectF
)
from PyQt6.QtGui import (
    QPainter, QColor, QPen, QBrush, QLinearGradient, QCursor, QKeySequence, QShortcut, QRegion,
    QPainterPath
)
from PyQt6.QtWidgets import QApplication, QLineEdit, QPlainTextEdit, QTextEdit

from config import ConfigManager
from styles import get_theme, THEMES, _rgba
from modules.pill_idle import IdlePillWidget
from modules.media_widget import MediaWidget
from modules.system_widget import SystemWidget
from services.memory_service import MemoryService, tips as memory_tips, trim_own_memory
from modules.quick_tools_widget import QuickToolsWidget
from modules.ai_settings import AISettingsDialog
from modules.shelf_widget import ShelfWidget
from modules.notes_widget import NotesWidget
from modules.focus_widget import FocusWidget
from services.clipboard_service import ClipboardService
from services.focus_timer_service import FocusTimerService, format_seconds
from services.build_watch_service import BuildWatchService
from services.automation_service import AutomationService
from modules.keys_widget import KeysWidget
from modules.automation_dialog import AutomationDialog
from modules.info_widget import InfoWidget
from modules.customize_dialog import CustomizeDialog
from modules.tab_registry import TAB_REGISTRY, DEFAULT_TABS, visible_groups
from services.info_service import InfoService
from services.tasks_service import TasksService
from services.day_service import DayService
from services.lyrics_service import LyricsService
from services.volume_service import VolumeService
from modules.tasks_widget import TasksWidget
from modules.day_widget import DayWidget
from modules.command_bar import CommandBar
from modules.agents_widget import AgentsWidget
from modules.home_widget import HomeWidget
from PyQt6.QtWidgets import QLabel
from modules.robo import mood_for
from services.agent_service import AgentService
from PyQt6.QtWidgets import QAbstractScrollArea, QAbstractSlider, QAbstractSpinBox, QComboBox
from services import win_input
import time

# Tab indices (kept stable so existing shortcuts keep working)
TAB_MEDIA, TAB_SYSTEM, TAB_AI, TAB_TOOLS, TAB_SHELF, TAB_NOTES, TAB_FOCUS, TAB_KEYS, TAB_INFO, TAB_TASKS, TAB_DAY, TAB_AGENTS, TAB_HOME = range(13)
TAB_KEY_TO_INDEX = {"media": TAB_MEDIA, "system": TAB_SYSTEM, "ai": TAB_AI, "tools": TAB_TOOLS,
                    "shelf": TAB_SHELF, "notes": TAB_NOTES, "focus": TAB_FOCUS, "keys": TAB_KEYS,
                    "info": TAB_INFO, "tasks": TAB_TASKS, "day": TAB_DAY, "agents": TAB_AGENTS,
                    "home": TAB_HOME}
TAB_AI = TAB_AGENTS        # the AI lives in the Agents tab now (old index 2 is an empty slot)
TAB_KEY_TO_INDEX["ai"] = TAB_AGENTS
TAB_NAMES = dict(TAB_KEY_TO_INDEX, sys=TAB_SYSTEM, clipboard=TAB_SHELF,
                 timer=TAB_FOCUS, automations=TAB_KEYS, todo=TAB_TASKS, water=TAB_DAY,
                 prayer=TAB_DAY)
NOTCH_SHOULDER = 14       # width of the curved "ears" joining the notch to the screen edge


def notch_path(w, h, expanded=False):
    """Smooth notch silhouette: flat top on the screen edge, soft S-curved
    shoulders flowing into the bezel, and round bottom corners."""
    from PyQt6.QtCore import QRectF
    from PyQt6.QtGui import QPainterPath
    e = NOTCH_SHOULDER
    r = min(24 if expanded else 16, (h - e) / 2, (w - 2 * e) / 2)
    k = 0.55                                           # bezier "roundness"
    p = QPainterPath()
    p.moveTo(0, 0)
    p.lineTo(w, 0)
    p.cubicTo(w - e * k, 0, w - e, e * (1 - k), w - e, e)            # right shoulder
    p.lineTo(w - e, h - r)
    p.arcTo(QRectF(w - e - 2 * r, h - 2 * r, 2 * r, 2 * r), 0, -90)   # bottom-right
    p.lineTo(e + r, h)
    p.arcTo(QRectF(e, h - 2 * r, 2 * r, 2 * r), 270, -90)             # bottom-left
    p.lineTo(e, e)
    p.cubicTo(e, e * (1 - k), e * k, 0, 0, 0)                         # left shoulder
    p.closeSubpath()
    return p


# Extra room per size choice: (pill width, pill height, panel width, panel height)
SIZE_PROFILES = {"compact": (0, 0, 0, 0), "comfortable": (30, 4, 24, 14), "roomy": (70, 8, 60, 30)}
NOTCH_EXTRA = (50, 0, 2 * 14 + 8, 10)   # the notch needs width for its curved shoulders
# The folded notch is slim, like a real one: total height per size choice
NOTCH_HEIGHTS = {"compact": 24, "comfortable": 28, "roomy": 32}
STRIP_HEIGHT = 5        # the resting "strip" when the island is tucked away

AUTOHIDE_DELAY_S = 0.7        # cursor away this long -> tuck the island back up
CLICK_MOVE_THRESHOLD = 4

class DynamicIslandWindow(QWidget):
    # title, message -> shown as a Windows toast by the tray icon
    notify = pyqtSignal(str, str)
    _update_done = pyqtSignal(str, str)

    def __init__(self, media_service, sys_service, ai_service, taskbar_service,
                 clipboard_service=None, timer_service=None, build_service=None,
                 automation_service=None, info_service=None):
        super().__init__()
        self.config = ConfigManager()
        self.theme_name = self.config.get("theme", "obsidian")
        self.theme = get_theme(self.theme_name)

        self.media_service = media_service
        self.sys_service = sys_service
        self.ai_service = ai_service
        self.taskbar_service = taskbar_service
        self.clipboard_service = clipboard_service or ClipboardService(self)
        self.timer_service = timer_service or FocusTimerService(self)
        self.build_service = build_service or BuildWatchService(parent=self)
        self.automation_service = automation_service or AutomationService(
            None, clipboard_service=self.clipboard_service, parent=self)
        self.automation_service.island_actions.update(self.island_actions())
        self.info_service = info_service or InfoService(self)
        self.tasks_service = TasksService(self)
        self.day_service = DayService(self)
        self.lyrics_service = LyricsService(self)
        self.volume_service = VolumeService(self)
        self.info_service.tasks = self.tasks_service
        self.info_service.day = self.day_service
        self.info_service.lyrics = self.lyrics_service
        self.command_bar = None
        self.agent_service = AgentService(self)
        self._robo_capture = None
        self._migrate_new_defaults()
        self._migrate_look()
        self._migrate_glass()
        self._migrate_ai()

        # State tracking
        self.is_expanded = False
        self.is_dragging = False
        self.drag_start_pos = QPoint()
        self.press_global_pos = QPoint()
        self.drag_out_active = False   # a file is being dragged out of the shelf
        self.drop_hovering = False     # something is being dragged over the island
        # Visibility state
        self.tucked = False            # auto-hide mode: slid up out of view
        self.fullscreen_hidden = False # hidden because a full-screen app is in front
        self.user_hidden = False       # hidden from the tray menu
        self.summoned = False          # opened via hotkey/tray: ignore fullscreen until closed
        self._away_since = None
        self._body = QRectF(0, 0, 10, 10)   # the visible island, in window coordinates
        self._morph = None
        self.prompting = False         # an Allow / Deny bar is showing in the folded island
        self._prompt_req = None
        # Click-through ("through mode") state
        self._passthrough = False      # window currently ignores the mouse
        self._zone_inside = False
        self._dwell_since = None
        self._dwell_blocked = False    # a click happened under the pill: don't pop open
        self._drag_in_since = None     # something is being dragged onto the pill
        self._drop_override = False

        # Dimensions
        self.top_offset = self.config.get("anchor_top_offset", 8)
        self.notch_mode = self.config.get("notch_mode", False)
        self._apply_size_profile()
        self.compact_w = self.base_compact_w

        # Window Flags
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.WindowStaysOnTopHint |
            Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAcceptDrops(True)

        # Timers for hover smoothing
        self.hover_timer = QTimer(self)
        self.hover_timer.setSingleShot(True)
        self.hover_timer.timeout.connect(self.expand)

        self.leave_timer = QTimer(self)
        self.leave_timer.setSingleShot(True)
        self.leave_timer.timeout.connect(self._auto_collapse)

        # Build UI and position
        self._build_ui()
        self._setup_connections()
        self._update_done.connect(self._on_update_done)
        self._setup_shortcuts()
        self._sync_window()
        self._body = self._target_rect()
        self._layout_children()
        self._setup_visibility()
        self._setup_glass()
        self._setup_keepalive()
        self.apply_eco()
        if self.config.get("remember_last_tab", True):
            last = self.config.get("last_tab", 0)
            if last == 2:
                last = TAB_AGENTS                        # the old AI tab
            if isinstance(last, int) and 0 <= last < self.stack.count():
                self._switch_tab(last, save=False)

        # Apply saved taskbar setting if configured
        if self.config.get("taskbar_autohide_macbook", False):
            self.taskbar_service.set_autohide(True)

    def _build_ui(self):
        # No top-level layout: the pill and the expanded panel are positioned
        # manually (see resizeEvent) so the grow/shrink animation never forces
        # the heavy expanded panel to re-layout on every frame.

        # 1. Idle Pill Widget (Visible when collapsed)
        self.idle_pill = IdlePillWidget(self.theme, self, info_service=self.info_service)
        self.idle_pill.music_enabled = bool(self.config.get("music_in_notch", True))
        self.idle_pill.set_slots(self.config.get("pill_left", "ai_dot"),
                                 self.config.get("pill_center", "clock"),
                                 self.config.get("pill_right", "battery_icon"))

        # 2. Expanded Container (Visible when expanded)
        # Allow / Deny bar shown in the folded island when an AI agent asks permission
        self.prompt_bar = QWidget(self)
        pl = QHBoxLayout(self.prompt_bar)
        pl.setContentsMargins(10, 0, 6, 0)
        pl.setSpacing(6)
        self.prompt_label = QLabel("")
        self.prompt_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self.prompt_label.setToolTip("Click for details")
        self.prompt_label.mousePressEvent = lambda e: self.open_tab(TAB_AGENTS)
        self.prompt_allow = QPushButton("Allow")
        self.prompt_deny = QPushButton("Deny")
        for b in (self.prompt_allow, self.prompt_deny):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFixedHeight(22)
        self.prompt_allow.clicked.connect(lambda: self._answer_prompt(True))
        self.prompt_deny.clicked.connect(lambda: self._answer_prompt(False))
        pl.addWidget(self.prompt_label, 1)
        pl.addWidget(self.prompt_allow)
        pl.addWidget(self.prompt_deny)
        self.prompt_bar.hide()

        # The panel lives inside a clip widget that follows the animated shape
        self.clip = QWidget(self)
        self.expanded_container = QWidget(self.clip)
        self.exp_layout = QVBoxLayout(self.expanded_container)
        self.exp_layout.setContentsMargins(0, 0, 0, 0)
        self.exp_layout.setSpacing(4)

        # Stack of Modules
        self.stack = QStackedWidget(self.expanded_container)
        self.media_widget = MediaWidget(self.theme, self)
        self.sys_widget = SystemWidget(self.theme, self)
        self._unused_slot = QWidget()        # keeps tab indices stable (was the AI tab)
        self.tools_widget = QuickToolsWidget(self.theme, self)
        self.shelf_widget = ShelfWidget(self.theme, self.clipboard_service, self)
        self.notes_widget = NotesWidget(self.theme, self.clipboard_service, self)
        self.focus_widget = FocusWidget(self.theme, self.timer_service, self.build_service, self)
        self.keys_widget = KeysWidget(self.theme, self.automation_service, self)
        self.info_widget = InfoWidget(self.theme, self.info_service, self)
        self.tasks_widget = TasksWidget(self.theme, self.tasks_service, self)
        self.day_widget = DayWidget(self.theme, self.day_service, self)
        self.agents_widget = AgentsWidget(self.theme, self.agent_service, self)

        self.stack.addWidget(self.media_widget) # Index 0
        self.stack.addWidget(self.sys_widget)   # Index 1
        self.stack.addWidget(self._unused_slot) # Index 2 (old AI tab, merged into Agents)
        self.stack.addWidget(self.tools_widget) # Index 3
        self.stack.addWidget(self.shelf_widget) # Index 4
        self.stack.addWidget(self.notes_widget) # Index 5
        self.stack.addWidget(self.focus_widget) # Index 6
        self.stack.addWidget(self.keys_widget)  # Index 7
        self.stack.addWidget(self.info_widget)  # Index 8
        self.stack.addWidget(self.tasks_widget) # Index 9
        self.stack.addWidget(self.day_widget)   # Index 10
        self.stack.addWidget(self.agents_widget)  # Index 11
        self.home_widget = HomeWidget(self.theme, self)
        self.stack.addWidget(self.home_widget)    # Index 12
        self.home_widget.open_tab.connect(self.open_tab_by_key)
        self.home_widget.open_settings.connect(self.open_customize)
        self.home_widget.robo_dropped.connect(self._robo_dropped)

        # Top bar: switches between the pages of the open group (e.g. Today · Tasks · Focus)
        # on the left; search, settings and close on the right
        bar = QHBoxLayout()
        bar.setContentsMargins(12, 6, 10, 0)
        bar.setSpacing(4)
        self.seg_row = QHBoxLayout()
        self.seg_row.setSpacing(3)
        bar.addLayout(self.seg_row)
        bar.addStretch()
        self.tool_buttons = []
        for text, tip, slot in (
                ("🔎", "Search & commands (Alt+Space)", lambda: self.toggle_command_bar()),
                ("⚙", "Settings", lambda: self.open_customize()),
                ("✕", "Close (Esc)", lambda: self.collapse())):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.setFixedSize(26, 22)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(slot)
            bar.addWidget(b)
            self.tool_buttons.append(b)
        self.seg_buttons = {}
        self._style_toolbar()
        self.exp_layout.addLayout(bar)
        self.exp_layout.addWidget(self.stack)

        # Bottom bar: up to 6 named groups (which pages, and their order, come from Settings)
        self.nav_row = QHBoxLayout()
        self.nav_row.setContentsMargins(10, 0, 10, 8)
        self.nav_row.setSpacing(4)
        self.nav_row.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.nav_buttons = {}
        self.nav_order = []
        self._last_in_group = dict(self.config.get("last_in_group", {}) or {})
        self._rebuild_nav()
        self.exp_layout.addLayout(self.nav_row)

        self.expanded_container.setGeometry(4, 4, self.expanded_w - 8, self.expanded_h - 8)
        self.expanded_container.hide()

    def _style_nav(self):
        t = self.theme
        nav = f"""
            QPushButton {{
                background: transparent; color: {t['text_secondary']};
                border: none; border-radius: 12px;
                padding: 4px 10px; font-size: 11px; font-weight: 600;
            }}
            QPushButton:hover {{ background: {t['card_bg']}; color: {t['text_primary']}; }}
            QPushButton:checked {{ background: {_rgba(t['accent'], 0.18)}; color: {t['accent']}; }}
        """
        for btn in self.nav_buttons.values():
            btn.setStyleSheet(nav)
        seg = f"""
            QPushButton {{
                background: transparent; color: {t['text_secondary']};
                border: 1px solid transparent; border-radius: 10px;
                padding: 2px 10px; font-size: 10px; font-weight: 600;
            }}
            QPushButton:hover {{ color: {t['text_primary']}; }}
            QPushButton:checked {{ background: {t['card_bg']}; color: {t['text_primary']};
                                   border-color: {t['border_color']}; }}
        """
        for btn in self.seg_buttons.values():
            btn.setStyleSheet(seg)

    @staticmethod
    def _drop_widget(w):
        w.hide()                # gone right away, not only at the next event-loop turn
        w.setParent(None)
        w.deleteLater()

    def _rebuild_nav(self):
        for row in (self.nav_row, self.seg_row):
            while row.count():
                item = row.takeAt(0)
                if item.widget():
                    self._drop_widget(item.widget())
        keys = [k for k in self.config.get("tabs_visible", DEFAULT_TABS) if k in TAB_REGISTRY]
        keys = keys or list(DEFAULT_TABS)
        self.nav_buttons, self.seg_buttons = {}, {}
        self.nav_order, self._group_pages, self._page_group = [], {}, {}
        for pos, (group, icon, name, pages) in enumerate(visible_groups(keys), start=1):
            indices = [TAB_KEY_TO_INDEX[k] for k, _label in pages]
            self._group_pages[group] = indices
            self.nav_order += indices
            for i in indices:
                self._page_group[i] = group
            btn = QPushButton(f"{icon} {name}")
            btn.setCheckable(True)
            names = " · ".join(label for _k, label in pages)
            btn.setToolTip(names + (f"  (Ctrl+{pos})" if pos <= 9 else ""))
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _, g=group: self._open_group(g))
            self.nav_row.addWidget(btn)
            self.nav_buttons[group] = btn
            if len(pages) > 1:
                for (key, label), i in zip(pages, indices):
                    sb = QPushButton(label.replace("&", "&&"), self.expanded_container)
                    sb.setCheckable(True)
                    sb.setCursor(Qt.CursorShape.PointingHandCursor)
                    sb.setToolTip(TAB_REGISTRY[key][2])
                    sb.clicked.connect(lambda _, i=i: self._switch_tab(i))
                    sb.hide()
                    self.seg_row.addWidget(sb)
                    self.seg_buttons[i] = sb
        self._style_nav()
        current = self.stack.currentIndex()
        self._switch_tab(current if current in self.nav_order else self.nav_order[0], save=False)

    def _open_group(self, group):
        pages = self._group_pages.get(group, [])
        last = self._last_in_group.get(group)
        self._switch_tab(last if last in pages else pages[0])

    def _switch_tab(self, index, save=True):
        self.stack.setCurrentIndex(index)
        group = self._page_group.get(index)
        for g, btn in self.nav_buttons.items():
            btn.setChecked(g == group)
        for i, sb in self.seg_buttons.items():
            sb.setVisible(self._page_group.get(i) == group)
            sb.setChecked(i == index)
        if group:
            self._last_in_group[group] = index
        if save:
            self.config.set("last_in_group", self._last_in_group)
            if self.config.get("remember_last_tab", True):
                self.config.set("last_tab", index)
        self._sync_memory_watch()

    def _sync_memory_watch(self):
        """Scan the RAM users only while the System tab is open."""
        if hasattr(self, "memory_service"):
            self.memory_service.watch(self.is_expanded and self.stack.currentIndex() == TAB_SYSTEM)

    def set_eco_mode(self, on):
        """Eco mode: lighter on RAM / CPU / battery. No blur, lyrics, weather or build watching,
        slower polling, and the local AI model leaves RAM right after answering."""
        on = bool(on)
        self.config.set("eco_mode", on)
        self.apply_eco()
        self.sys_widget.set_eco(on)
        self.idle_pill.flash("🌿 Eco mode on" if on else "Eco mode off", self.theme["success"], 2200)
        if self.memory_service.last:
            self.memory_service.refresh()

    def apply_eco(self):
        eco = bool(self.config.get("eco_mode", False))
        for obj, normal, slow in ((self.sys_service.timer, 1000, 3000),
                                  (self.media_service.timer, 1200, 2500),
                                  (self.idle_pill.anim_timer, 50, 100),
                                  (getattr(self.media_widget, "anim_timer", None), 50, 120),
                                  (getattr(self.notices_service, "timer", None), 700, 1500),
                                  (self.fullscreen_timer, 700, 1400)):
            if obj is not None:
                obj.setInterval(slow if eco else normal)
        if hasattr(self, "_blur_timer"):
            self._apply_capture_setting()
            if getattr(self, "_blur_ok", False) and self._blur_wanted():
                self._blur_timer.start()
            else:
                self._blur_timer.stop()
                self._blur_pixmap = None
        if eco:
            self.lyrics_service._set_line("") if hasattr(self.lyrics_service, "_set_line") else None
            QTimer.singleShot(1500, trim_own_memory)
        else:
            self.weather_service.refresh()

    def island_actions(self):
        """Callbacks the automation engine can trigger."""
        return {
            "island_toggle": self.summon,
            "quick_note": self.quick_note,
            "see_screen": lambda: (self.open_tab(TAB_AI), self.ai_service.analyze_screen()),
            "open_tab": lambda name: self.open_tab(TAB_NAMES.get(name.strip().lower(), TAB_MEDIA)),
            "focus": lambda minutes: self.timer_service.start(minutes, "Focus"),
            "collapse": self.collapse,
            "through_toggle": self.toggle_through_mode,
            "island_visibility": self.toggle_visibility,
            "color_picker": lambda: self.pick_color(),
            "brightness_service": lambda: getattr(self, "brightness_service", None),
            "style_toggle": lambda: self.set_style(not self.notch_mode),
            "command_bar": self.toggle_command_bar,
            "add_task": lambda phrase="": (self.tasks_service.add(phrase) if phrase.strip()
                                           else self.open_tab_by_key("tasks")),
            "water": lambda: self.day_service.add_water(),
            "pomodoro": lambda: self.timer_service.start_pomodoro(),
        }

    def run_dialog(self, dlg):
        """Show a settings window above the island (which normally floats over everything)."""
        hwnd = int(self.winId()) if self.windowHandle() else None
        was_summoned, self.summoned = self.summoned, True     # keep the island visible meanwhile
        self._dialog_depth = getattr(self, "_dialog_depth", 0) + 1
        win_input.set_topmost(hwnd, False)
        try:
            dlg.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
            dlg.show()
            dlg.raise_()
            dlg.activateWindow()
            return dlg.exec()
        finally:
            self._dialog_depth = max(0, self._dialog_depth - 1)
            if not self._dialog_depth:
                win_input.set_topmost(hwnd, True)
            self.summoned = was_summoned

    def open_customize(self, page=None):
        """The one Settings window (look, tabs, info, visibility, shortcuts, and links to the rest)."""
        if getattr(self, "_settings_open", False):
            return
        self._settings_open = True
        try:
            dlg = CustomizeDialog(self.theme, self.info_service, self)
            if isinstance(page, int):
                dlg.tabs.setCurrentIndex(page)
            if self.run_dialog(dlg):
                self.apply_customization()
        finally:
            self._settings_open = False

    def self_update(self):
        """Fetch the newest version from GitHub and restart into it (source installs only)."""
        import subprocess
        import threading
        root = os.path.dirname(os.path.abspath(__file__))
        if getattr(sys, "frozen", False) or not os.path.isdir(os.path.join(root, ".git")):
            self.notify.emit("Update", "This copy was not installed with git, so it can't update itself.")
            return
        self.idle_pill.flash("⬆ Checking for updates…", self.theme["accent"], 8000)
        flags = {"creationflags": 0x08000000} if sys.platform == "win32" else {}

        def work():
            try:
                before = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, **flags).stdout
                pull = subprocess.run(["git", "pull", "--ff-only"], cwd=root, capture_output=True, text=True,
                                      timeout=120, **flags)
                after = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, **flags).stdout
                if pull.returncode != 0:
                    self._update_done.emit("failed", (pull.stderr or pull.stdout).strip()[-200:])
                elif before == after:
                    self._update_done.emit("current", "")
                else:
                    subprocess.run([sys.executable.replace("pythonw.exe", "python.exe"), "-m", "pip", "install",
                                    "-q", "-r", "requirements.txt"], cwd=root, capture_output=True, timeout=600, **flags)
                    self._update_done.emit("updated", "")
            except Exception as e:
                self._update_done.emit("failed", str(e)[:200])
        threading.Thread(target=work, daemon=True).start()

    def _on_update_done(self, result, detail):
        import subprocess
        if result == "current":
            self.idle_pill.flash("✓ You have the newest version", self.theme["success"], 4000)
        elif result == "failed":
            self.idle_pill.flash("⚠ Update failed", self.theme["danger"], 5000)
            self.notify.emit("Update failed", detail or "Could not reach GitHub.")
        else:
            self.idle_pill.flash("⬆ Updated. Restarting…", self.theme["success"], 3000)
            root = os.path.dirname(os.path.abspath(__file__))
            # The new copy closes this one when it starts
            subprocess.Popen([sys.executable, os.path.join(root, "app.py")], cwd=root)

    def apply_customization(self):
        """Re-read layout / visibility settings and apply them live."""
        self.idle_pill.set_slots(self.config.get("pill_left", "none"),
                                 self.config.get("pill_center", "robo"),
                                 self.config.get("pill_right", "none"))
        self.notch_mode = self.config.get("notch_mode", False)
        self.idle_pill.music_enabled = bool(self.config.get("music_in_notch", True))
        if hasattr(self, "_blur_timer"):
            self._apply_capture_setting()
        if getattr(self, "_blur_ok", False):
            if self._blur_wanted():
                self._blur_timer.start()
            else:
                self._blur_timer.stop()
        self._apply_size_profile()
        self.compact_w = self.base_compact_w + self._activity_extra()
        self._rebuild_nav()
        theme = self.config.get("theme", self.theme_name)
        # Milk glass is light: it needs dark text, and the other glasses need light text
        material = self.config.get("glass_material", "frosted")
        if theme == "glass" and material == "milk":
            theme = "glass_light"
        elif theme == "glass_light" and material != "milk":
            theme = "glass"
        if theme != self.config.get("theme"):
            self.config.set("theme", theme)
        if theme != self.theme_name:
            self.set_theme(theme)
        self._apply_visibility_mode()
        self._sync_window()
        if not self.user_hidden and not self.fullscreen_hidden:
            self._settle()
        self.update_reserved_space()
        self.update()

    def rebind_core_hotkeys(self):
        """(Re)register the open-island and command-bar hotkeys from the config.

        Returns a list of shortcuts that another program already owns."""
        hk = getattr(self, "hotkey_service", None)
        if hk is None or not hk.available:
            return []
        bound = self.__dict__.setdefault("_bound_hotkeys", {})
        problems = []
        for hid, key, default, label in ((1, "global_hotkey", "Ctrl+Alt+Space", "Open island"),
                                         (2, "command_bar_hotkey", "Alt+Space", "Command bar")):
            text = self.config.get(key, default)
            if bound.get(hid) == text:
                continue
            hk.unregister(hid)
            if text and hk.register(hid, text):
                bound[hid] = text
            else:
                bound[hid] = None
                if text:
                    from services.hotkey_owner import guess_owner
                    problems.append(f"{label}: {text} — {guess_owner(text)}")
        return problems

    def open_automations(self):
        dlg = AutomationDialog(self.theme, self.automation_service, self)
        self.run_dialog(dlg)

    def open_tab(self, index):
        """Show the island expanded on a given tab (used by menus, tray, hotkey)."""
        self.summoned = True
        self.user_hidden = False
        self.tucked = False
        self.show()
        self.expand()
        self._switch_tab(index)

    def summon(self):
        """Global-hotkey entry point: toggle the island open and focus it."""
        if self.is_expanded and self.isActiveWindow():
            self.collapse()
            return
        self.summoned = True
        self.user_hidden = False
        self.fullscreen_hidden = False
        self.tucked = False
        self.show()
        self.expand()
        self.raise_()
        self.activateWindow()
        if self.stack.currentIndex() == TAB_NOTES:
            self.notes_widget.focus_editor()

    def quick_note(self):
        """Open the Notes tab with the cursor ready to type."""
        self.open_tab(TAB_NOTES)
        self.raise_()
        self.activateWindow()
        self.notes_widget.focus_editor()

    def _setup_shortcuts(self):
        ctx = Qt.ShortcutContext.WindowShortcut
        for pos in range(1, 10):
            sc = QShortcut(QKeySequence(f"Ctrl+{pos}"), self, context=ctx)
            sc.activated.connect(lambda p=pos: self._shortcut_tab(p))
        esc = QShortcut(QKeySequence(Qt.Key.Key_Escape), self, context=ctx)
        esc.activated.connect(self.collapse)
        for keys, step in (("Ctrl+Tab", 1), ("Ctrl+Shift+Tab", -1)):
            sc = QShortcut(QKeySequence(keys), self, context=ctx)
            sc.activated.connect(lambda s=step: self._cycle_tab(s))

    def _shortcut_tab(self, pos):
        groups = list(self.nav_buttons)
        if pos <= len(groups):
            self.expand()
            self._open_group(groups[pos - 1])

    def _cycle_tab(self, step):
        cur = self.stack.currentIndex()
        pos = self.nav_order.index(cur) if cur in self.nav_order else 0
        self._switch_tab(self.nav_order[(pos + step) % len(self.nav_order)])

    def _setup_connections(self):
        # Media updates
        self.media_service.media_updated.connect(self.idle_pill.update_media)
        self.media_service.media_updated.connect(self.media_widget.update_media)
        self.media_widget.play_pause_clicked.connect(self.media_service.toggle_play_pause)
        self.media_widget.next_clicked.connect(self.media_service.next_track)
        self.media_widget.prev_clicked.connect(self.media_service.previous_track)

        # System updates
        self.sys_service.stats_updated.connect(self.idle_pill.update_system)
        self.sys_service.stats_updated.connect(self.sys_widget.update_system)
        self.memory_service = MemoryService(parent=self)
        self.memory_service.updated.connect(
            lambda r: self.sys_widget.update_memory(r, memory_tips(r, self.config.get("eco_mode", False))))
        self.sys_widget.eco_toggled.connect(self.set_eco_mode)
        self.sys_widget.set_eco(self.config.get("eco_mode", False))

        # AI updates & Vision
        self.ai_service.status_changed.connect(self.idle_pill.update_agent_status)

        self.idle_pill.activity_changed.connect(self._on_pill_activity)

        # Shelf: keep the island open while dragging files out of it
        self.shelf_widget.count_changed.connect(self.idle_pill.set_shelf_count)
        self.idle_pill.set_shelf_count(len(self.shelf_widget.paths))
        self.shelf_widget.drag_out_started.connect(self._on_drag_out_started)
        self.shelf_widget.drag_out_finished.connect(self._on_drag_out_finished)

        # Live activities in the compact pill
        self.timer_service.tick.connect(self._on_timer_tick)
        self.timer_service.finished.connect(self._on_timer_finished)
        self.build_service.jobs_changed.connect(self._on_build_jobs)
        self.build_service.job_finished.connect(self._on_build_finished)
        self.tools_widget.open_tab_requested.connect(self._switch_tab)
        self.tools_widget.pick_color_requested.connect(self.pick_color)

        # Lyrics + real volume
        self.media_service.media_updated.connect(self.lyrics_service.update_media)
        self.media_service.art_changed.connect(self.idle_pill.set_album_art)
        self.media_service.art_changed.connect(self.media_widget.set_album_art)
        self.media_service.art_changed.connect(self._on_album_art)
        self.media_service.media_updated.connect(self._on_media_for_width)
        self.media_service.media_updated.connect(self._repaint_strip)
        self.lyrics_service.line_changed.connect(self.media_widget.set_lyric)
        self.lyrics_service.line_changed.connect(lambda _l: self.idle_pill.update())
        self.volume_service.volume_changed.connect(self.media_widget.set_volume)
        self.volume_service.volume_changed.connect(self.tools_widget.set_volume)
        self.media_widget.volume_requested.connect(self.volume_service.set_percent)
        self.media_widget.mute_clicked.connect(self.volume_service.toggle_mute)
        self.tools_widget.volume_changed.connect(self.volume_service.set_percent)
        self.volume_service.volume_changed.connect(self._on_volume_hud)
        from services.brightness_service import BrightnessService
        self.brightness_service = BrightnessService(self)
        self.brightness_service.brightness_changed.connect(self._on_brightness_hud)
        self._brightness_seen = None
        self._volume_seen = None
        self._volume_hud_timer = QTimer(self)
        self._volume_hud_timer.setSingleShot(True)
        self._volume_hud_timer.timeout.connect(self._clear_level_hud)
        self.volume_service.refresh()

        # CrestIsland-style extras: notices, privacy dots, breaks, weather
        from services.notices_service import NoticesService
        from services.breaks_service import BreaksService
        from services.weather_service import WeatherService
        self.notices_service = NoticesService(self)
        self.notices_service.notice.connect(self._on_notice)
        self.notices_service.privacy_changed.connect(self.idle_pill.set_privacy)
        self.sys_service.stats_updated.connect(self.notices_service.update_power)
        self.breaks_service = BreaksService(self)
        self.breaks_service.paused = lambda: self.fullscreen_hidden or self.timer_service.running
        self.breaks_service.eye_break.connect(self._on_eye_break)
        self.breaks_service.long_break.connect(self._on_long_break)
        self.weather_service = WeatherService(self)
        self.info_service.weather = self.weather_service
        self.weather_service.updated.connect(self._on_weather)
        self.weather_service.start()

        # AI agents (Claude Code / Codex)
        self.agent_service.changed.connect(self._on_agents_changed)
        self.agent_service.permission_requested.connect(self._on_agent_permission)
        self.agent_service.finished.connect(self._on_agent_finished)
        self.agent_service.needs_attention.connect(self._on_agent_attention)
        self.agents_widget.ask_about_window.connect(self._robo_dropped)
        self.agents_widget.question_submitted.connect(self._robo_question)
        self.agents_widget.chat_submitted.connect(self._on_prompt_submitted)
        self.agents_widget.see_screen.connect(self.ai_service.analyze_screen)
        self.agents_widget.clipboard_action.connect(self.ai_service.process_clipboard)
        self.agents_widget.open_ai_settings.connect(self.open_settings_dialog)
        self.ai_service.status_changed.connect(self.agents_widget.set_ai_status)
        self.agents_widget.set_model(self.ai_service.model_label())
        self.agents_widget.message.connect(lambda m: self.idle_pill.flash(m[:60], self.theme["accent"], 3500))
        self.ai_service.response_ready.connect(self._robo_answer)

        # Tasks, water, prayer
        self.tasks_service.reminder.connect(self._on_task_reminder)
        self.tasks_service.changed.connect(self._sync_task_alert)
        self.day_service.water_reminder.connect(self._on_water_reminder)
        self.day_service.prayer_time.connect(self._on_prayer_time)
        self.day_service.changed.connect(self.idle_pill.update)

        # Custom info
        self.sys_service.stats_updated.connect(self.info_service.update_system)
        self.media_service.media_updated.connect(self.info_service.update_media)
        self.info_widget.customize_requested.connect(self.open_customize)

        # Automations
        self.keys_widget.edit_requested.connect(self.open_automations)
        self.automation_service.feedback.connect(
            lambda msg: self.idle_pill.flash(msg, self.theme["accent"], 2000))
        self.automation_service.keep_awake_changed.connect(
            lambda on: self.idle_pill.set_activity("awake", "☕ Awake", None, self.theme["warning"], priority=1)
            if on else self.idle_pill.clear_activity("awake"))

    # ------------------------------------------------------ Live activities
    def _on_pill_activity(self, active):
        """Grow the pill while a live activity (timer, build, toast) is shown."""
        self._refresh_compact_width()

    def _on_media_for_width(self, _media=None):
        self._refresh_compact_width()

    def _refresh_compact_width(self):
        want = self.base_compact_w + self._activity_extra()
        if abs(want - self.compact_w) >= 10:
            self.compact_w = want
            if not self.is_expanded and not self.prompting and not self.tucked:
                self._settle(220)

    def _on_timer_tick(self, remaining, total, running):
        if remaining <= 0:
            self.idle_pill.clear_activity("timer")
            return
        icon = "⏱" if running else "⏸"
        progress = 1.0 - (remaining / total) if total else None
        self.idle_pill.set_activity("timer", f"{icon} {self.timer_service.label} {format_seconds(remaining)}",
                                    progress, self.theme["accent_secondary"], priority=20)

    def _on_timer_finished(self, label):
        self.idle_pill.flash(f"🔔 {label} done!", self.theme["success"], 10000)
        self.notify.emit("⏱️ Timer finished", f"Your {label.lower()} session is over.")
        if self.config.get("sound_effects", True):
            QApplication.beep()

    def _on_build_jobs(self, jobs):
        if not jobs:
            self.idle_pill.clear_activity("build")
            return
        import time as _time
        first = jobs[0]
        elapsed = format_seconds(_time.time() - first["started"])
        extra = f" +{len(jobs) - 1}" if len(jobs) > 1 else ""
        self.idle_pill.set_activity("build", f"🔨 {first['name']}{extra} {elapsed}",
                                    None, self.theme["warning"], priority=10)

    def _on_build_finished(self, name, duration):
        self.idle_pill.flash(f"✅ {name} · {format_seconds(duration)}", self.theme["success"], 8000)
        self.notify.emit("🔨 Task finished", f"{name} finished after {format_seconds(duration)}.")

    # --------------------------------------------------------- AI agents
    def _migrate_new_defaults(self):
        """Give existing users the Agents tab and Robo once (they can remove them again)."""
        if self.config.get("agents_migrated", False):
            return
        tabs = list(self.config.get("tabs_visible", DEFAULT_TABS))
        if "agents" not in tabs:
            tabs.insert(1 if tabs else 0, "agents")
            self.config.set("tabs_visible", tabs)
        if self.config.get("pill_left", "robo") == "ai_dot":
            self.config.set("pill_left", "robo")
        self.config.set("agents_migrated", True)

    def _migrate_ai(self):
        """One AI place: the old AI tab merged into Agents/Robo; Qwen 3.5 (free) as the default AI."""
        c = self.config
        if c.get("ai_v2_migrated", False):
            return
        tabs = [t for t in c.get("tabs_visible", DEFAULT_TABS) if t != "ai"]
        if "agents" not in tabs:
            tabs.insert(1 if tabs else 0, "agents")
        c.set("tabs_visible", tabs)
        if c.get("ai_provider", "ollama") == "local" or (c.get("ai_provider") == "gemini"
                                                          and not c.get("gemini_api_key", "")):
            c.set("ai_provider", "ollama")
        if c.get("ollama_model", "") in ("", "llama3", "llama3.2-vision"):
            c.set("ollama_model", "qwen3.5:4b")
        if c.get("active_ai_model", "").startswith("gemini-1."):
            c.set("active_ai_model", "gemini-2.5-flash")
        c.set("ai_v2_migrated", True)

    def _migrate_glass(self):
        if self.config.get("look_v3_migrated", False):
            return
        self.config.set("theme", "glass")
        self.config.set("look_v3_migrated", True)
        self.theme_name = "glass"
        self.theme = get_theme("glass")

    def _migrate_look(self):
        """One-time switch to the minimal black look (everything can be changed back in Settings)."""
        if self.config.get("look_v2_migrated", False):
            return
        c = self.config
        for key, value in (("theme", "midnight"), ("pill_left", "none"), ("pill_center", "robo"),
                           ("pill_right", "none"), ("compact_width", 76), ("visibility_mode", "strip")):
            c.set(key, value)
        tabs = [t for t in c.get("tabs_visible", DEFAULT_TABS) if t != "home"]
        c.set("tabs_visible", ["home"] + tabs)
        c.set("look_v2_migrated", True)
        self.theme_name = "midnight"
        self.theme = get_theme("midnight")

    def _on_volume_hud(self, percent, muted):
        """Show the volume in the island whenever it changes (keyboard keys, slider, other apps)."""
        if self._volume_seen is None:           # first reading at startup: no popup
            self._volume_seen = (percent, muted)
            return
        if (percent, muted) == self._volume_seen:
            return
        self._volume_seen = (percent, muted)
        icon = "🔇" if muted or percent == 0 else "🔉" if percent < 50 else "🔊"
        self.idle_pill.set_activity("volume", f"{icon} {'Muted' if muted else str(percent) + '%'}",
                                    0.0 if muted else percent / 100, self.theme["accent"], priority=60)
        self._volume_hud_timer.start(1600)
        if self.tucked and not self.user_hidden and not self.fullscreen_hidden:
            self._reveal()

    # --------------------------------------------- notices, breaks, sun, colour
    def _on_weather(self, _w):
        self.idle_pill.update()
        self._apply_sun_theme()

    def _on_notice(self, text, role):
        if self.config.get("notices_enabled", True):
            self.idle_pill.flash(text, self.theme.get(role, self.theme["accent"]), 2600)

    def _on_eye_break(self):
        self.idle_pill.flash("👀 Look at something far away for 20 seconds", self.theme["accent"], 20000)

    def _on_long_break(self):
        self.idle_pill.flash("🧘 You've been at it an hour: stand up and stretch", self.theme["success"], 15000)
        self.notify.emit("🧘 Time for a short break", "An hour of screen time. Stretch, drink some water, rest your eyes.")

    def _is_daytime(self):
        w = getattr(self.weather_service, "current", None) if hasattr(self, "weather_service") else None
        if w is not None:
            return bool(w["is_day"])
        import datetime as _dt
        try:
            times = self.day_service.prayer_times()
            now = _dt.datetime.now()
            return times["Sunrise"] <= now < times["Maghrib"]
        except Exception:
            return 7 <= _dt.datetime.now().hour < 19

    def _apply_sun_theme(self):
        """Light glass by day, dark glass at night, if chosen."""
        if not self.config.get("glass_follow_sun", False):
            return
        want = "milk" if self._is_daytime() else "frosted"
        if self.config.get("glass_material", "frosted") != want:
            self.config.set("glass_material", want)
            self.apply_customization()

    def pick_color(self):
        from modules.color_picker import ColorPicker
        self.collapse()

        def start():
            self._picker = ColorPicker()
            self._picker.picked.connect(self._on_color_picked)
            self._picker.start()
        QTimer.singleShot(350, start)

    def _on_color_picked(self, color):
        from modules.color_picker import color_formats
        f = color_formats(color)
        QApplication.clipboard().setText(f["hex"])
        recent = [c for c in self.config.get("recent_colors", []) if c != f["hex"]]
        self.config.set("recent_colors", [f["hex"]] + recent[:9])
        self.idle_pill.flash(f"🎨 {f['hex']} copied  ·  {f['rgb']}", self.theme["accent"], 4000)

    def _clear_level_hud(self):
        self.idle_pill.clear_activity("volume")

    def _on_brightness_hud(self, level):
        if self._brightness_seen is None:           # first reading at startup: no popup
            self._brightness_seen = level
            return
        if level == self._brightness_seen:
            return
        self._brightness_seen = level
        self.idle_pill.set_activity("volume", f"☀ {level}%", level / 100, self.theme["warning"], priority=60)
        self._volume_hud_timer.start(1600)
        if self.tucked and not self.user_hidden and not self.fullscreen_hidden:
            self._reveal()

    def _style_toolbar(self):
        t = self.theme
        for b in getattr(self, "tool_buttons", []):
            b.setStyleSheet(f"""QPushButton {{ background: transparent; border: none; border-radius: 11px;
                color: {t['text_secondary']}; font-size: 12px; }}
                QPushButton:hover {{ background: {t['card_bg']}; color: {t['text_primary']}; }}""")
        if hasattr(self, "prompt_label"):
            self.prompt_label.setStyleSheet(f"color: {t['text_primary']}; font-size: 11px; font-weight: 600;")
            self.prompt_allow.setStyleSheet(f"QPushButton {{ background: {t['success']}; color: #000000; border: none;"
                                            " border-radius: 11px; padding: 0 14px; font-size: 11px; font-weight: 700; }")
            self.prompt_deny.setStyleSheet(f"QPushButton {{ background: {t['card_bg']}; color: {t['text_primary']};"
                                           f" border: 1px solid {t['border_color']}; border-radius: 11px;"
                                           " padding: 0 14px; font-size: 11px; font-weight: 700; }")

    # Allow / Deny inside the folded island
    def _sync_prompt_state(self):
        pending = self.agent_service.pending
        want = (bool(pending) and not self.is_expanded and self.config.get("agent_inline_prompt", True)
                and not self.fullscreen_hidden and not self.user_hidden)
        if want:
            req = pending[0]
            self._prompt_req = req["id"]
            more = f" (+{len(pending) - 1})" if len(pending) > 1 else ""
            self.prompt_label.setText(f"🟠 Allow: {req['summary']}?{more}")
            self.tucked = False
        self.prompting = want
        return want

    def _sync_prompt(self):
        was = self.prompting
        want = self._sync_prompt_state()
        if want and not self.isVisible():
            self._body = self._hidden_rect()
            self.show()
        if want != was or want:
            self._update_passthrough()
            self._settle(240)

    def _answer_prompt(self, allow):
        if self._prompt_req:
            self.agent_service.decide(self._prompt_req, allow)
            self.idle_pill.flash("✓ Allowed, continuing" if allow else "✕ Denied",
                                 self.theme["success" if allow else "danger"], 2200)

    def _agent_sound(self):
        if self.config.get("agent_sounds", True) and self.config.get("sound_effects", True):
            QApplication.beep()

    def _on_agents_changed(self):
        status, activity = self.agent_service.summary()
        self.idle_pill.set_robo_mood(mood_for(status))
        if self.agent_service.pending:
            req = self.agent_service.pending[0]
            self.idle_pill.set_activity("agent", f"🙋 {req['agent']} asks: {req['summary']}", None,
                                        self.theme["warning"], priority=40)
        elif status == "working" and activity:
            self.idle_pill.set_activity("agent", activity, None, self.theme["accent"], priority=5)
        elif status == "waiting":
            self.idle_pill.set_activity("agent", "🙋 Your AI is waiting for you", None,
                                        self.theme["warning"], priority=35)
        else:
            self.idle_pill.clear_activity("agent")
        self._sync_prompt()
        self.update()

    def _on_agent_permission(self, req):
        self._agent_sound()
        self.notify.emit(f"🙋 {req['agent']} needs permission", f"{req['summary']}\n{req['detail'][:120]}")
        if (self.config.get("agent_auto_open", True) and not self.fullscreen_hidden
                and not self.config.get("agent_inline_prompt", True)):
            self.open_tab(TAB_AGENTS)

    def _on_agent_attention(self, message):
        self._agent_sound()
        self.notify.emit("🙋 Your AI is waiting", message[:160])

    def _on_agent_finished(self, info):
        where = f" · {info['project']}" if info.get("project") else ""
        self.idle_pill.flash(f"✅ {info['agent']} finished{where}", self.theme["success"], 9000)
        self._agent_sound()
        self.notify.emit(f"✅ {info['agent']} finished{where}", (info.get("answer") or "Done.")[:200])

    # Robo dragged onto a window: capture it, then ask the connected AI about it
    def _robo_dropped(self, global_pos):
        self.collapse()
        QTimer.singleShot(450, lambda: self._robo_capture_at(global_pos))

    def _robo_capture_at(self, global_pos):
        screen = QApplication.screenAt(global_pos.toPoint()) or QApplication.primaryScreen()
        ratio = screen.devicePixelRatio() or 1.0
        title, pixmap = "this screen", None
        hit = win_input.window_at(global_pos.x() * ratio, global_pos.y() * ratio)
        if hit:
            title, (l, t, r, b) = hit
            sg = screen.geometry()
            pixmap = screen.grabWindow(0, int(l / ratio) - sg.x(), int(t / ratio) - sg.y(),
                                       int((r - l) / ratio), int((b - t) / ratio))
        if pixmap is None or pixmap.isNull():
            pixmap = screen.grabWindow(0)
        self._robo_capture = (title or "this window", pixmap)
        self.open_tab(TAB_AGENTS)
        self.raise_()
        self.activateWindow()
        self.agents_widget.start_question(self._robo_capture[0])

    def _robo_question(self, text):
        if not self._robo_capture:
            return
        title, pixmap = self._robo_capture
        self.ai_service.ask_about_pixmap(
            pixmap, f"This is a screenshot of the window “{title}”. {text}", title="Robo")

    def _robo_answer(self, title, content):
        self.agents_widget.show_answer(title, content)
        if not self.is_expanded:
            self.idle_pill.flash("👾 Robo has an answer", self.theme["accent"], 5000)

    # ---------------------------------------------- Tasks / water / prayer
    def _on_task_reminder(self, task):
        self._sync_task_alert()
        self.idle_pill.flash(f"⏰ {task['title']}", self.theme["warning"], 12000)
        self.notify.emit("⏰ Reminder", task["title"])
        if self.config.get("sound_effects", True):
            QApplication.beep()

    def _sync_task_alert(self):
        ringing = self.tasks_service.ringing()
        if ringing:
            extra = f" +{len(ringing) - 1}" if len(ringing) > 1 else ""
            self.idle_pill.set_activity("task", f"⏰ {ringing[0]['title']}{extra}", None,
                                        self.theme["warning"], priority=30)
        else:
            self.idle_pill.clear_activity("task")
        self.idle_pill.update()

    def _on_water_reminder(self):
        self.idle_pill.flash("💧 Time for some water", self.theme["accent"], 8000)
        self.notify.emit("💧 Drink water", f"{self.day_service.water_ml} of {self.day_service.water_goal} ml today.")

    def _on_prayer_time(self, name):
        self.idle_pill.flash(f"🕌 Time for {name}", self.theme["success"], 20000)
        self.notify.emit("🕌 Prayer time", f"It is time for {name}.")
        if self.config.get("prayer_pause_media", False) and self.media_service.current_media.get("is_playing"):
            self.media_service.toggle_play_pause()

    def open_tab_by_key(self, key):
        self.open_tab(TAB_KEY_TO_INDEX.get(key, TAB_MEDIA))
        if key == "tasks":
            self.raise_()
            self.activateWindow()
            self.tasks_widget.focus_input()

    def toggle_command_bar(self):
        if self.command_bar is None:
            self.command_bar = CommandBar(self.theme, self)
        self.command_bar.update_theme(self.theme)
        self.command_bar.toggle()

    # ----------------------------------------- Wheel / arrow page switching
    def wheelEvent(self, event):
        if not self.is_expanded or event.angleDelta().y() == 0:
            return super().wheelEvent(event)
        w = QApplication.widgetAt(QCursor.pos())
        while w is not None and w is not self:
            if isinstance(w, (QAbstractScrollArea, QAbstractSlider, QAbstractSpinBox, QComboBox)):
                return  # let lists, sliders and editors keep the wheel
            w = w.parentWidget()
        self._cycle_tab(-1 if event.angleDelta().y() > 0 else 1)
        event.accept()

    def keyPressEvent(self, event):
        if self.is_expanded and event.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            self._cycle_tab(-1 if event.key() == Qt.Key.Key_Left else 1)
            event.accept()
            return
        super().keyPressEvent(event)

    # -------------------------------------------------------- Drag & drop
    def _on_drag_out_started(self):
        self.drag_out_active = True
        self.leave_timer.stop()

    def _on_drag_out_finished(self):
        self.drag_out_active = False
        if not self.body_global().contains(QCursor.pos()):
            self.leave_timer.start(self.config.get("collapse_delay_ms", 300))

    def dragEnterEvent(self, event):
        mime = event.mimeData()
        if self.drag_out_active:
            event.ignore()
            return
        if mime.hasUrls() or mime.hasText():
            self.drop_hovering = True
            self.leave_timer.stop()
            self.expand()
            self._switch_tab(TAB_SHELF if mime.hasUrls() else TAB_NOTES, save=False)
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if self.drop_hovering:
            event.acceptProposedAction()

    def dragLeaveEvent(self, event):
        self.drop_hovering = False
        self.leave_timer.start(max(600, self.config.get("collapse_delay_ms", 300)))

    def dropEvent(self, event):
        self.drop_hovering = False
        mime = event.mimeData()
        local = [u.toLocalFile() for u in mime.urls() if u.isLocalFile()] if mime.hasUrls() else []
        if local:
            added = self.shelf_widget.add_paths(local)
            self.idle_pill.flash(f"📥 {added} added to shelf" if added else "📥 Already on shelf",
                                 self.theme["accent"], 2500)
            self._switch_tab(TAB_SHELF)
        elif mime.hasText():
            self.notes_widget.append_text(mime.text())
            self._switch_tab(TAB_NOTES)
        event.acceptProposedAction()

    def _on_prompt_submitted(self, prompt):
        auto_vision = self.config.get("ai_auto_capture_screen", False)
        self.ai_service.ask_ai(prompt, include_screen=auto_vision)

    def open_settings_dialog(self):
        """AI settings: Qwen 3.5 on this laptop (free), a free cloud, or your own key."""
        self.run_dialog(AISettingsDialog(self.theme, self.ai_service, self))
        self.ai_service.clear_history()
        self.agents_widget.set_model(self.ai_service.model_label())

    def target_screen(self):
        """The monitor the island lives on: primary (default), the one with the cursor, or a chosen one.

        Never "wherever the window happens to be": after sleep or unplugging a monitor
        that place can be stale or gone, which made the island disappear."""
        screens = QApplication.screens()
        choice = self.config.get("island_monitor", "primary")
        if choice == "cursor":
            s = QApplication.screenAt(QCursor.pos())
            if s is not None:
                return s
        elif choice not in ("primary", "", None):
            for s in screens:
                if s.name() == choice:
                    return s
        return QApplication.primaryScreen() or (screens[0] if screens else None)

    def _get_screen_geometry(self):
        screen = self.target_screen()
        return screen.geometry() if screen is not None else QRect(0, 0, 1280, 800)

    def _apply_size_profile(self):
        """Window sizes from the configured size + style (the notch gets extra room)."""
        dw, dh, dew, deh = SIZE_PROFILES.get(self.config.get("island_size", "comfortable"),
                                             SIZE_PROFILES["comfortable"])
        if self.notch_mode:
            nw, nh, new, neh = NOTCH_EXTRA
            dw, dh, dew, deh = dw + nw, dh + nh, dew + new, deh + neh
        self.base_compact_w = int(self.config.get("compact_width", 200)) + dw
        self.compact_h = int(self.config.get("compact_height", 36)) + dh
        if self.notch_mode:
            self.compact_h = NOTCH_HEIGHTS.get(self.config.get("island_size", "comfortable"), 28)
        self.expanded_w = int(self.config.get("expanded_width", 490)) + dew
        # Shelf / Focus tabs need a little more room for their lists
        self.expanded_h = max(int(self.config.get("expanded_height", 200)), 240) + deh + 24   # + toolbar

    # --------------------------------------------- keep apps below the notch
    def _wants_reserved_space(self):
        native = QApplication.platformName() == "windows"   # never with test/offscreen windows
        return (bool(self.config.get("push_windows_down", False)) and win_input.IS_WINDOWS and native
                and not self.user_hidden and not self.fullscreen_hidden and not self.tucked
                and not self._autohide_enabled() and self.isVisible())

    def update_reserved_space(self):
        """Reserve a strip at the top so maximized windows start below the notch/island."""
        if not hasattr(self, "reservation"):
            from services.appbar import TopReservation
            self.reservation = TopReservation()
            # A hidden helper window owns the reservation, so the island itself can move freely
            self._appbar_owner = QWidget(None, Qt.WindowType.Tool)
            self._appbar_owner.winId()
        if not self._wants_reserved_space() or not self.windowHandle():
            self.reservation.release()
            return
        logical = self.compact_h if self.notch_mode else self.top_offset + self.compact_h + 4
        ratio = self.windowHandle().devicePixelRatio() or 1.0
        self.reservation.reserve(int(self._appbar_owner.winId()), int(self.winId()), round(logical * ratio))

    def release_reserved_space(self):
        if hasattr(self, "reservation"):
            self.reservation.release()

    def _activity_extra(self):
        """Extra pill width needed to show the current live activity text."""
        act = self.idle_pill.current_activity()
        if not act:
            if self.idle_pill.music_mode():
                return max(0, 150 - self.base_compact_w)
            return 0
        from PyQt6.QtGui import QFontMetrics, QFont
        text_w = QFontMetrics(QFont("Segoe UI", 10, QFont.Weight.DemiBold)).horizontalAdvance(act["text"])
        sides = sum(34 for slot in self.idle_pill.slots if slot not in ("none", "")) + 2 * NOTCH_SHOULDER + 24
        return max(0, min(430, text_w + sides) - self.base_compact_w)

    def _oy(self):
        """Gap between the top of the screen and the island (0 for the notch)."""
        return 0 if self.notch_mode else self.top_offset

    def _win_size(self):
        w = max(self.expanded_w, self.base_compact_w + 400, 480) + 8
        return w, self._oy() + self.expanded_h + 8

    def _win_rect(self):
        w, h = self._win_size()
        return QRect(self._centered_x(w), self._get_screen_geometry().y(), w, h)

    def _sync_window(self):
        """Put the (transparent, mostly click-through) window where it belongs. Rarely changes."""
        rect = self._win_rect()
        if QWidget.geometry(self) != rect:
            self.setGeometry(rect)

    def _centered(self, w, h, y):
        return QRectF((self.width() - w) / 2, y, w, h)

    def _compact_rect(self):
        return self._centered(min(self.compact_w, self.width() - 8), self.compact_h, self._oy())

    def _expanded_rect(self):
        return self._centered(self.expanded_w, self.expanded_h, self._oy())

    def _strip_rect(self):
        if self.idle_pill.is_playing and self.config.get("music_in_notch", True):
            return self._centered(170, STRIP_HEIGHT, 0)      # wider: shows the song's progress
        return self._centered(max(46, min(120, self.base_compact_w * 0.5)), STRIP_HEIGHT, 0)

    def _prompt_rect(self):
        return self._centered(min(self.width() - 8, 470), max(34, self.compact_h + 6), self._oy())

    def _hidden_rect(self):
        r = self._target_rect()
        return QRectF(r.x(), -r.height() - 6, r.width(), r.height())

    def _strip_mode(self):
        return self.config.get("visibility_mode", "always") == "strip"

    def _target_rect(self):
        """Where the body should be for the current state."""
        if self.is_expanded:
            return self._expanded_rect()
        if self.prompting:
            return self._prompt_rect()
        if self.tucked and self._strip_mode():
            return self._strip_rect()
        return self._compact_rect()

    def body_global(self):
        """The visible island on screen (the window itself is larger and transparent)."""
        b, g = self._body.toRect(), QWidget.geometry(self)
        return QRect(g.x() + b.x(), g.y() + b.y(), b.width(), b.height())

    def _settle(self, duration=260):
        """Animate the body to where it should be now."""
        if getattr(self, "_leaving", False):
            return                      # sliding away: don't pull it back
        if not self.isVisible():
            self._finish_morph()
            self._body = self._target_rect()
            self._layout_children()
            return
        self._morph_to(self._target_rect(), duration, self._settled)

    def _settled(self):
        self._update_mask()

    def _update_mask(self):
        """When the pill is clickable (click-through off), only its own area takes the mouse."""
        if self.is_expanded or self._passthrough or self._morphing():
            self.clearMask()
        else:
            self.setMask(QRegion(self._body.toRect().adjusted(-2, 0, 2, 2)))

    def _rest_y(self):
        return self._get_screen_geometry().y() + self._oy()



    def _centered_x(self, width):
        """X for a window of `width`, honoring the user's shift along the top edge."""
        geom = self._get_screen_geometry()
        x = int(geom.x() + (geom.width() - width) / 2 + int(self.config.get("island_offset_x", 0)))
        return max(geom.x() + 4, min(x, geom.x() + geom.width() - width - 4))

    def _reposition_compact(self):
        self._sync_window()
        self._settle(0)

    def expand(self):
        if self.is_expanded:
            return
        self.tucked = False
        self.prompting = False
        self._leaving = False
        self.is_expanded = True
        self.setWindowOpacity(1.0)
        self._update_passthrough()
        self.clearMask()
        if not self.isVisible():
            self._body = self._hidden_rect() if not self.user_hidden else self._compact_rect()
            self.show()
        self.idle_pill.hide()
        self.prompt_bar.hide()
        self.expanded_container.show()
        self._fade_in_content()
        self._morph_to(self._expanded_rect(), 420, None, spring=True)
        self._sync_memory_watch()

    def collapse(self):
        if not self.is_expanded:
            return
        self.is_expanded = False
        self.summoned = False
        self._zone_inside = True    # don't treat the cursor as "just arrived"
        self._dwell_blocked = True  # ...and don't reopen until it has left
        self.expanded_container.hide()
        self._sync_prompt_state()
        self._update_passthrough()
        self._settle(320)
        self._sync_memory_watch()
        if self.config.get("eco_mode", False):
            QTimer.singleShot(1200, trim_own_memory)       # hand unused memory back to Windows



    # ------------------------------------------------ shape morph (smooth)
    # ------------------------------------------------ shape morph (smooth)
    def _fade_in_content(self):
        """Panel content fades in while the island grows (instead of popping in).

        One effect and one animation are created once and reused; the effect is
        only switched off afterwards (never deleted while something animates it)."""
        if getattr(self, "_content_effect", None) is None:
            from PyQt6.QtWidgets import QGraphicsOpacityEffect
            self._content_effect = QGraphicsOpacityEffect(self.expanded_container)
            self.expanded_container.setGraphicsEffect(self._content_effect)
            self._content_fade = QPropertyAnimation(self._content_effect, b"opacity", self)
            self._content_fade.setStartValue(0.0)
            self._content_fade.setEndValue(1.0)
            self._content_fade.setDuration(260)
            self._content_fade.setEasingCurve(QEasingCurve.Type.OutCubic)
            self._content_fade.finished.connect(self._content_fade_done)
            self._content_delay = QTimer(self)
            self._content_delay.setSingleShot(True)
            self._content_delay.setInterval(90)
            self._content_delay.timeout.connect(self._content_fade.start)
        self._content_fade.stop()
        self._content_effect.setOpacity(0.0)
        self._content_effect.setEnabled(True)
        self._content_delay.start()

    def _content_fade_done(self):
        # Switched off (not deleted): a disabled effect costs nothing when painting
        self._content_effect.setOpacity(1.0)
        self._content_effect.setEnabled(False)

    def _morph_to(self, target, duration=260, on_done=None, spring=False):
        """Animate the painted body. The real window never moves or resizes."""
        old = getattr(self, "_morph", None)
        if old is not None:
            old.stop()
            old.deleteLater()
            self._morph = None
        target = QRectF(target)
        self._morph_done = on_done
        if duration <= 0 or not self.isVisible():
            self._body = target
            self._layout_children()
            self.update()
            self._on_morph_finished()
            return
        self.clearMask()
        self._morph = QVariantAnimation(self)
        self._morph.setStartValue(QRectF(self._body))
        self._morph.setEndValue(target)
        self._morph.setDuration(duration)
        if spring:
            curve = QEasingCurve(QEasingCurve.Type.OutBack)
            curve.setOvershoot(0.55)          # soft spring: a hint of bounce, no wobble
        else:
            curve = QEasingCurve(QEasingCurve.Type.OutQuint)   # calm, soft landing
        self._morph.setEasingCurve(curve)
        self._morph.valueChanged.connect(self._on_morph_frame)
        self._morph.finished.connect(self._on_morph_finished)
        self._morph.start()

    def _on_morph_frame(self, rect):
        self._body = QRectF(rect)
        self._layout_children()
        self.update()

    def _on_morph_finished(self):
        m = getattr(self, "_morph", None)
        if m is not None:
            self._body = QRectF(m.endValue())
        self._layout_children()
        self.update()
        done, self._morph_done = getattr(self, "_morph_done", None), None
        if done is not None:
            done()
        else:
            self._update_mask()

    def _morphing(self):
        m = getattr(self, "_morph", None)
        return m is not None and m.state() == m.State.Running

    def _finish_morph(self):
        """Jump a running animation to its end state."""
        if self._morphing():
            self._morph.stop()
            self._on_morph_finished()

    def _layout_children(self):
        """Place the pill, prompt bar and panel for the current (possibly animating) body."""
        body = self._body
        side = NOTCH_SHOULDER + 2 if self.notch_mode else 4
        top = 2 if self.notch_mode else 4
        inner = QRect(int(body.x()) + side, int(body.y()) + top,
                      max(0, int(body.width()) - 2 * side), max(0, int(body.height()) - 2 * top))
        folded = not self.is_expanded
        self.idle_pill.setGeometry(inner)
        self.idle_pill.setVisible(folded and not self.prompting and body.height() >= 16)
        self.prompt_bar.setGeometry(inner)
        self.prompt_bar.setVisible(folded and self.prompting and body.height() >= 24)
        inset = max(0, side - 2)             # keep content inside the notch's curved sides
        clip = body.adjusted(inset, 0, -inset, -2).toRect()
        self.clip.setGeometry(clip)
        self.clip.setVisible(self.is_expanded)
        cw = self.expanded_w - 2 * side
        # The panel stays put on screen; only the clip around it grows or shrinks
        self.expanded_container.setGeometry(int((self.width() - cw) / 2) - clip.x(),
                                            self._oy() + top - clip.y(), cw, self.expanded_h - 2 * top - 2)

    # -------------------------------------------------------- Visibility
    def _setup_visibility(self):
        # Auto-hide: watch the cursor at the top edge
        self.reveal_timer = QTimer(self)
        self.reveal_timer.setInterval(80)
        self.reveal_timer.timeout.connect(self._autohide_tick)
        # Through mode: follow the cursor without ever receiving mouse events
        self.through_timer = QTimer(self)
        self.through_timer.setInterval(50)
        self.through_timer.timeout.connect(self._through_tick)
        # Full-screen apps: check what is in front
        self.fullscreen_timer = QTimer(self)
        self.fullscreen_timer.setInterval(700)
        self.fullscreen_timer.timeout.connect(self._fullscreen_tick)
        self.fullscreen_timer.start()
        self._apply_visibility_mode()

    def showEvent_reserve(self):
        QTimer.singleShot(0, self.update_reserved_space)

    def _autohide_enabled(self):
        return self.config.get("visibility_mode", "always") in ("autohide", "strip")

    def _apply_visibility_mode(self):
        if self._autohide_enabled():
            self.reveal_timer.start()
        else:
            self.reveal_timer.stop()
            if self.tucked:
                self._reveal()
        if self._through_enabled():
            self.through_timer.start()
        else:
            self.through_timer.stop()
            self.setWindowOpacity(1.0)
        self._update_passthrough()

    # ------------------------------------------------------ Through mode
    def _through_enabled(self):
        return bool(self.config.get("through_mode", True))

    def toggle_through_mode(self, on=None):
        on = (not self._through_enabled()) if on is None else bool(on)
        self.config.set("through_mode", on)
        self._apply_visibility_mode()
        self.idle_pill.flash("👻 Clicks pass through me" if on else "🖱️ Pill is clickable again",
                             self.theme["accent"], 2200)

    def _update_passthrough(self):
        """The folded pill ignores the mouse in through mode; the open island and prompts never do."""
        want = (self._through_enabled() and not self.is_expanded and not self.prompting
                and not self._drop_override and not self.is_dragging)
        if want != self._passthrough:
            self._passthrough = want
            if self.windowHandle():
                win_input.set_click_through(int(self.winId()), want)
            if not want:
                self.setWindowOpacity(1.0)
        if not self._morphing():
            self._update_mask()

    # ------------------------------------------- staying visible (sleep, unlock, monitors)
    def _setup_keepalive(self):
        app = QApplication.instance()
        app.screenAdded.connect(self._on_screens_changed)
        app.screenRemoved.connect(self._on_screens_changed)
        app.primaryScreenChanged.connect(self._on_screens_changed)
        for s in app.screens():
            s.geometryChanged.connect(self._on_screens_changed)
        app.screenAdded.connect(lambda s: s.geometryChanged.connect(self._on_screens_changed))
        self._watchdog = QTimer(self)
        self._watchdog.setInterval(2500)
        self._watchdog.timeout.connect(self._keepalive_tick)
        self._watchdog.start()
        self._cursor_screen = None
        self._dialog_depth = 0
        QTimer.singleShot(3000, self.recover)          # settle after a slow login / autostart
        self._last_tick = time.time()

    def _should_be_visible(self):
        return not (self.user_hidden or self.fullscreen_hidden or getattr(self, "_leaving", False)
                    or (self.tucked and not self._strip_mode()))

    def _on_screens_changed(self, *_):
        QTimer.singleShot(400, self.recover)

    def recover(self):
        """Put the island back where it belongs and make sure it can be seen."""
        self._sync_window()
        if self.windowHandle():
            win_input.set_click_through(int(self.winId()), self._passthrough)
            if not getattr(self, "_dialog_depth", 0):
                win_input.set_topmost(int(self.winId()), True)
        if self._should_be_visible():
            if not self.isVisible():
                self._glide_in()
            else:
                self._settle(0)
        self.update_reserved_space()

    def _repaint_strip(self, _media=None):
        if self.tucked:
            self.update()

    def _keepalive_tick(self):
        # A big gap between ticks means the laptop slept (or the session was locked):
        # bring the island back. Wall-clock time jumps over sleep; the timer does not run.
        now = time.time()
        slept = now - getattr(self, "_last_tick", now) > 15
        self._last_tick = now
        if slept:
            self.fullscreen_hidden = False
            for delay in (800, 3000):
                QTimer.singleShot(delay, self.recover)
        self._sun_ticks = getattr(self, "_sun_ticks", 0) + 1
        if self._sun_ticks % 24 == 0:          # about once a minute
            self._apply_sun_theme()
        # Follow the cursor to another monitor, if chosen
        if self.config.get("island_monitor", "primary") == "cursor" and not self.is_expanded:
            s = QApplication.screenAt(QCursor.pos())
            if s is not None and s is not self._cursor_screen:
                self._cursor_screen = s
                self._sync_window()
                self._settle(0)
        if self.is_dragging or self._morphing():
            return
        wrong_place = QWidget.geometry(self) != self._win_rect()
        missing = self._should_be_visible() and not self.isVisible()
        if wrong_place or missing:
            self.recover()
        elif self.windowHandle() and not getattr(self, "_dialog_depth", 0) and win_input.IS_WINDOWS:
            win_input.set_topmost(int(self.winId()), True)     # Windows can drop topmost after sleep

    def showEvent(self, event):
        super().showEvent(event)
        # The native window may be new: re-apply the click-through style
        if self.windowHandle():
            win_input.set_click_through(int(self.winId()), self._passthrough)
        self.showEvent_reserve()

    def _hot_zone(self):
        """Pill area plus the strip between it and the top edge of the screen."""
        g = self.body_global()
        top = self._get_screen_geometry().y()
        return QRect(g.x() - 8, top, g.width() + 16, max(g.bottom() - top + 1, 8))

    def _through_tick(self):
        self._through_step(QCursor.pos(), win_input.mouse_button_down(), time.monotonic())

    def _through_step(self, pos, button_down, now):
        """One step of the through-mode state machine (separate so tests can drive it)."""
        if self.is_expanded:
            # We may never get a leaveEvent if we opened under a still cursor
            if (not self.body_global().adjusted(-6, -6, 6, 6).contains(pos) and not button_down
                    and not self._should_stay_open() and not self.leave_timer.isActive()
                    and not self.summoned):
                self.leave_timer.start(self.config.get("collapse_delay_ms", 300))
            return
        if not self.isVisible() or self.tucked or self.prompting or self._morphing():
            return
        inside = self._hot_zone().contains(pos)
        if not inside:
            self._zone_inside = False
            self._dwell_since = None
            self._drag_in_since = None
            self._dwell_blocked = False
            if self._drop_override and not button_down:
                self._drop_override = False
            self._update_passthrough()
            if self.windowOpacity() != 1.0:
                self.setWindowOpacity(1.0)
            return

        entered = not self._zone_inside
        self._zone_inside = True
        if entered:
            # Arriving with a button held = dragging something towards the island
            self._drag_in_since = now if button_down else None
        if not self._drop_override:
            self.setWindowOpacity(float(self.config.get("through_opacity", 0.35)))
            if self.windowHandle():  # re-assert in case the style was reset
                win_input.set_click_through(int(self.winId()), True)

        if button_down:
            self._dwell_since = None
            if self._drag_in_since is None:
                self._dwell_blocked = True       # a click on whatever is underneath
            elif now - self._drag_in_since >= 0.25 and not self._drop_override:
                self._drop_override = True       # become a drop target for the drag
                self._update_passthrough()
            return
        self._drag_in_since = None
        if self._drop_override:
            self._drop_override = False
            self._update_passthrough()

        how = self.config.get("through_open", "edge")
        at_edge = pos.y() <= self._get_screen_geometry().y() + 1
        triggering = (how == "dwell") or (how == "edge" and at_edge)
        if self._dwell_blocked or not triggering:
            self._dwell_since = None
            return
        if self._dwell_since is None:
            self._dwell_since = now
        elif now - self._dwell_since >= int(self.config.get("through_dwell_ms", 350)) / 1000:
            self._dwell_since = None
            self.expand()

    def toggle_visibility(self):
        """Manual show / hide (hotkey, tray, right-click menu)."""
        self.set_user_hidden(not self.user_hidden)
        if not self.user_hidden:
            self.idle_pill.flash("👋 Back", self.theme["accent"], 1200)

    def set_style(self, notch):
        """Switch between the floating island and the notch, live."""
        self.notch_mode = bool(notch)
        self.config.set("notch_mode", self.notch_mode)
        self._apply_size_profile()
        self.compact_w = self.base_compact_w + self._activity_extra()
        if self.is_expanded:
            self.collapse()
        self._sync_window()
        self._settle()
        self.update_reserved_space()
        self.idle_pill.flash("📱 Notch" if self.notch_mode else "🏝️ Island", self.theme["accent"], 1500)

    def set_user_hidden(self, hidden):
        """Manual hide / show."""
        self.user_hidden = hidden
        if hidden:
            self.collapse()
            self._glide_out()
        else:
            self.tucked = False
            self.fullscreen_hidden = False
            self._glide_in()

    def _tuck(self):
        """Get out of the way: shrink to a thin strip (strip mode) or slide off the top (auto-hide)."""
        if self.tucked or self.is_expanded or self.prompting:
            return
        self.tucked = True
        self._away_since = None
        if self._strip_mode():
            self._settle(300)
        else:
            self._glide_out(duration=300)



    def _reveal(self, animate=True):
        if self.user_hidden or self.fullscreen_hidden:
            return
        self.tucked = False
        self._away_since = None
        if not self.isVisible():
            self._glide_in(duration=300 if animate else 0)
        else:
            self._settle(280 if animate else 0)

    def _peeking(self):
        return bool(self.config.get("peek_on_activity", True) and self.idle_pill.flash_activity)

    def _autohide_tick(self):
        if self.user_hidden or self.fullscreen_hidden or self.is_dragging:
            return
        pos = QCursor.pos()
        geom = self._get_screen_geometry()
        zone = int(self.config.get("reveal_zone_px", 220))
        center_x = geom.x() + geom.width() / 2
        at_top = (geom.contains(pos) and pos.y() <= geom.y() + 2
                  and abs(pos.x() - center_x) <= max(zone, self.body_global().width() / 2 + 60))
        if self.tucked:
            if at_top or self._peeking():
                self._reveal()
            return
        near = self.body_global().adjusted(-40, -10, 40, 40).contains(pos)
        if (self.is_expanded or near or at_top or self.summoned or self._peeking()
                or self._should_stay_open()):
            self._away_since = None
            return
        if self._away_since is None:
            self._away_since = time.monotonic()
        elif time.monotonic() - self._away_since >= AUTOHIDE_DELAY_S:
            self._tuck()

    def _fullscreen_tick(self):
        self._refresh_compact_width()
        enabled = ((self.config.get("hide_in_fullscreen", True) or self.config.get("hide_for_apps"))
                   and (win_input.IS_WINDOWS
                        or (win_input.IS_LINUX and QApplication.platformName() == "xcb")))
        if not enabled:
            if self.fullscreen_hidden:
                self._leave_fullscreen_hide()
            return
        if self.summoned or self.user_hidden:
            return
        hwnd = int(self.winId()) if self.windowHandle() else None
        apps = [a.lower() for a in self.config.get("hide_for_apps", []) if a]
        if win_input.fullscreen_app_active(hwnd) or (apps and win_input.foreground_process_name() in apps):
            self._fs_clear_ticks = 0
            if not self.fullscreen_hidden:
                self.fullscreen_hidden = True
                self.collapse()
                self._glide_out(duration=160)
        elif self.fullscreen_hidden:
            # Come back only after a moment, so switching tabs in a game doesn't flicker it
            self._fs_clear_ticks = getattr(self, "_fs_clear_ticks", 0) + 1
            if self._fs_clear_ticks >= 2:
                self._leave_fullscreen_hide()

    def _leave_fullscreen_hide(self):
        self.fullscreen_hidden = False
        if self.user_hidden or (self.tucked and not self._strip_mode()):
            return
        self._glide_in()

    def resizeEvent(self, event):
        if not self._morphing():
            self._body = self._target_rect()
        self._layout_children()
        if event is not None:
            super().resizeEvent(event)

    def _animate_to(self, *_args, **_kwargs):
        """Kept for older call sites: just settle into the current state."""
        self._settle()

    # ------------------------------------------- gliding show / hide
    # ------------------------------------------- gliding show / hide
    def _glide_out(self, on_done=None, duration=260):
        """Slide up into the top edge, then hide."""
        self._glide_done = on_done
        self._leaving = True
        if not self.isVisible():
            self._glide_out_finished()
            return
        self._morph_to(self._hidden_rect(), duration, self._glide_out_finished)

    def _glide_out_finished(self):
        self._leaving = False
        self.hide()
        self.setWindowOpacity(1.0)
        self.update_reserved_space()     # give the space back while hidden
        done, self._glide_done = getattr(self, "_glide_done", None), None
        if done:
            done()

    def _glide_in(self, duration=340):
        """Appear from the top edge."""
        self._leaving = False
        self._sync_window()
        if not self.isVisible():
            self._finish_morph()
            self._body = self._hidden_rect()
            self._layout_children()
            self.setWindowOpacity(1.0)
            self.show()
        self._settle(duration)
        QTimer.singleShot(0, self.update_reserved_space)



    def _stop_glide(self):
        self._finish_morph()

    def _should_stay_open(self):
        """Don't yank the island away while the user is typing or dragging."""
        if self.drag_out_active or self.drop_hovering:
            return True
        focus = QApplication.focusWidget()
        typing = isinstance(focus, (QLineEdit, QPlainTextEdit, QTextEdit)) and self.isAncestorOf(focus)
        return typing and self.isActiveWindow()

    def _auto_collapse(self):
        if self.body_global().contains(QCursor.pos()) or self._should_stay_open():
            return
        self.collapse()

    def changeEvent(self, event):
        # Clicking anywhere else closes the island (useful after hotkey summon)
        if event.type() == QEvent.Type.ActivationChange and not self.isActiveWindow():
            if self.is_expanded and not self.drag_out_active:
                self.leave_timer.start(self.config.get("collapse_delay_ms", 300))
        super().changeEvent(event)

    def enterEvent(self, event):
        # The window is larger than the island: only react when the cursor is on the island itself
        if (getattr(self, "_leaving", False) or self.user_hidden
                or not self.body_global().adjusted(-4, -4, 4, 4).contains(QCursor.pos())):
            return super().enterEvent(event)
        self.leave_timer.stop()
        if not self.is_expanded and self.config.get("expand_on_hover", True):
            delay = self.config.get("hover_delay_ms", 120)
            self.hover_timer.start(delay)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.hover_timer.stop()
        if self.is_expanded and not self._should_stay_open():
            delay = self.config.get("collapse_delay_ms", 300)
            self.leave_timer.start(delay)
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.is_dragging = True
            self.press_global_pos = event.globalPosition().toPoint()
            self.drag_start_pos = self.press_global_pos - self.frameGeometry().topLeft()
            event.accept()
        elif event.button() == Qt.MouseButton.MiddleButton:
            # Middle-click anywhere on the island: play / pause
            self.media_service.toggle_play_pause()
            event.accept()
        elif event.button() == Qt.MouseButton.RightButton:
            self._show_context_menu(event.globalPosition().toPoint())
            event.accept()

    def mouseMoveEvent(self, event):
        if self.is_dragging and event.buttons() == Qt.MouseButton.LeftButton:
            new_pos = event.globalPosition().toPoint() - self.drag_start_pos
            self.move(new_pos.x(), self.y())      # slide along the top edge only
            event.accept()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.is_dragging:
            self.is_dragging = False
            moved = (event.globalPosition().toPoint() - self.press_global_pos).manhattanLength()
            if moved <= CLICK_MOVE_THRESHOLD:
                # Plain click on the pill opens it (no hover-and-wait needed)
                if not self.is_expanded and self.config.get("click_to_expand", True):
                    self.hover_timer.stop()
                    self.expand()
                event.accept()
                return
            # Remember where it was dropped (snaps to center when close to the middle)
            geom = self._get_screen_geometry()
            offset = int(self.x() + self.width() / 2 - (geom.x() + geom.width() / 2))
            self.config.set("island_offset_x", 0 if abs(offset) < 60 else offset)
            self._sync_window()
            event.accept()

    def _show_context_menu(self, pos):
        menu = QMenu(self)
        menu.setStyleSheet(f"""
            QMenu {{
                background-color: {self.theme['bg_color']};
                color: {self.theme['text_primary']};
                border: 1px solid {self.theme['border_color']};
                border-radius: 8px;
                padding: 4px;
            }}
            QMenu::item {{
                padding: 6px 16px;
                border-radius: 4px;
            }}
            QMenu::item:selected {{
                background-color: {self.theme['card_bg']};
                color: {self.theme['accent']};
            }}
        """)

        # Settings Dialog Action
        settings_action = menu.addAction("⚙ Settings…")
        settings_action.triggered.connect(self.open_customize)

        # MacBook Taskbar Toggle
        is_autohide = self.taskbar_service.is_autohide_enabled()
        mb_action = menu.addAction("🍏 MacBook Mode (Auto-Hide Taskbar)")
        mb_action.setCheckable(True)
        mb_action.setChecked(is_autohide)
        mb_action.triggered.connect(lambda: self.taskbar_service.set_autohide(not is_autohide))

        menu.addSeparator()

        # Theme submenu
        theme_menu = menu.addMenu("🎨 Select Theme")
        for key, val in THEMES.items():
            action = theme_menu.addAction(val["name"])
            action.triggered.connect(lambda checked, k=key: self.set_theme(k))

        # Notch Mode Toggle
        style_menu = menu.addMenu("📱 Style: Island or Notch")
        island_style = style_menu.addAction("🏝️ Floating island")
        island_style.setCheckable(True)
        island_style.setChecked(not self.notch_mode)
        island_style.triggered.connect(lambda: self.set_style(False))
        notch_style = style_menu.addAction("📱 Notch (attached to the top edge)")
        notch_style.setCheckable(True)
        notch_style.setChecked(self.notch_mode)
        notch_style.triggered.connect(lambda: self.set_style(True))
        menu.addAction("🙈 Hide Island (show again from tray or hotkey)").triggered.connect(
            lambda: self.set_user_hidden(True))

        # Quick reach actions
        menu.addAction("📥 Open Shelf").triggered.connect(lambda: self.open_tab(TAB_SHELF))
        menu.addAction("📝 Quick Note").triggered.connect(self.quick_note)
        menu.addAction("✅ Add Task / Reminder").triggered.connect(lambda: self.open_tab_by_key("tasks"))
        menu.addAction("🔎 Command Bar").triggered.connect(self.toggle_command_bar)
        focus_menu = menu.addMenu("⏱️ Start Focus Timer")
        for minutes in self.config.get("focus_presets_min", [5, 25, 50]):
            focus_menu.addAction(f"{minutes} minutes").triggered.connect(
                lambda _, m=minutes: self.timer_service.start(m, "Focus"))
        if self.timer_service.active:
            focus_menu.addAction("⏹ Stop timer").triggered.connect(self.timer_service.stop)

        through = menu.addAction("👻 Click-Through Pill (don't block what's under it)")
        through.setCheckable(True)
        through.setChecked(self._through_enabled())
        through.triggered.connect(lambda on: self.toggle_through_mode(on))
        autohide = menu.addAction("🫥 Hide at Top (show when cursor touches top)")
        autohide.setCheckable(True)
        autohide.setChecked(self._autohide_enabled())
        autohide.triggered.connect(self._toggle_autohide)
        menu.addAction("⌨️ Automations & Hotkeys…").triggered.connect(self.open_automations)
        awake = menu.addAction("☕ Keep Awake")
        awake.setCheckable(True)
        awake.setChecked(self.automation_service.keep_awake)
        awake.triggered.connect(lambda on: self.automation_service.set_keep_awake(on))

        # AI Companion Quick Trigger
        ai_action = menu.addAction("👾 Ask Robo (AI)")
        ai_action.triggered.connect(lambda: self.open_tab(TAB_AI))

        # Screen vision quick trigger
        vision_action = menu.addAction("👁️ Capture Screen & Ask AI")
        vision_action.triggered.connect(lambda: (self.open_tab(TAB_AI), self.ai_service.analyze_screen()))

        menu.addSeparator()
        quit_action = menu.addAction("❌ Exit Dynamic Island")
        quit_action.triggered.connect(sys.exit)

        menu.exec(pos)

    def _toggle_autohide(self, on):
        self.config.set("visibility_mode", "strip" if on else "always")
        self._apply_visibility_mode()
        if on:
            self.idle_pill.flash("Touch the top edge to show me", self.theme["accent"], 2500)

    def _toggle_notch_mode(self):
        self.set_style(not self.notch_mode)

    def set_theme(self, theme_key):
        self.theme_name = theme_key
        self.theme = get_theme(theme_key)
        self.config.set("theme", theme_key)

        # Propagate to child widgets
        self.idle_pill.update_theme(self.theme)
        self.media_widget.update_theme(self.theme)
        self.sys_widget.update_theme(self.theme)
        self.tools_widget.update_theme(self.theme)
        self.shelf_widget.update_theme(self.theme)
        self.notes_widget.update_theme(self.theme)
        self.focus_widget.update_theme(self.theme)
        self.keys_widget.update_theme(self.theme)
        self.info_widget.update_theme(self.theme)
        self.tasks_widget.update_theme(self.theme)
        self.day_widget.update_theme(self.theme)
        self.agents_widget.update_theme(self.theme)
        self.home_widget.update_theme(self.theme)
        self._style_toolbar()
        self._style_nav()
        self.update()

    def paintEvent(self, event):
        from services import glass
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        body = self._body
        painter.translate(body.topLeft())
        w, h = body.width(), body.height()

        status = self.agent_service.summary()[0]
        glow = {"working": self.theme["warning"], "waiting": self.theme["warning"],
                "done": self.theme["success"]}.get(status)
        if glow is None and self._album_color is not None and self.idle_pill.is_playing and not self.is_expanded:
            glow = self._album_color
        if h < 14:
            # Resting strip: a small soft tab on the top edge
            painter.setPen(Qt.PenStyle.NoPen)
            c = QColor(glow) if glow is not None else QColor(self.theme["text_secondary"])
            c.setAlpha(210 if glow is not None else 120)
            media = self.media_service.current_media
            if self.idle_pill.is_playing and self.config.get("music_in_notch", True):
                # Song progress: a faint track with the played part filled in
                c.setAlpha(70)
                painter.setBrush(QBrush(c))
                painter.drawRoundedRect(QRectF(0, -h, w, 2 * h), h, h)
                dur = max(1.0, float(media.get("duration_sec", 0) or 1))
                done = max(0.0, min(1.0, float(media.get("position", media.get("position_sec", 0))) / dur))
                fill = QColor(self._album_color or QColor(self.theme["accent"]))
                fill.setAlpha(230)
                painter.setBrush(QBrush(fill))
                painter.drawRoundedRect(QRectF(0, -h, max(h, w * done), 2 * h), h, h)
                return
            painter.setBrush(QBrush(c))
            painter.drawRoundedRect(QRectF(0, -h, w, 2 * h), h, h)
            return

        if self.notch_mode:
            path = notch_path(w, h, h > self.compact_h + 12)
        else:
            # Corner radius eases between pill and panel as the body grows
            grow = max(0.0, min(1.0, (h - self.compact_h) / max(1.0, self.expanded_h - self.compact_h)))
            radius = min(h / 2, self.compact_h / 2 + grow * (26 - self.compact_h / 2))
            path = QPainterPath()
            path.addRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), radius, radius)
        mat = glass.material(self.theme, self.config.get("glass_material", "frosted")
                             if self.theme.get("glass") else "solid")
        if mat["name"] == "solid":
            mat["tint"] = QColor(self.theme["pill_gradient_end"])
        blur = self._blur_pixmap if self._blur_ok and self._blur_wanted() else None
        if blur is not None and (blur.width() < int(w) - 2 or blur.height() < int(h) - 2):
            blur = None                       # stale picture from a smaller shape: skip a frame
        elif blur is not None:
            blur = blur.copy(0, 0, int(w), int(h))
        glass.paint_glass(painter, path, QRectF(0, 0, w, h), mat, blur=blur,
                          glow=QColor(glow) if glow is not None else None, notch=self.notch_mode)

    # ------------------------------------------------ frosted backdrop
    def _setup_glass(self):
        from services import glass
        self._blur_pixmap = None
        self._album_color = None
        self._blur_ok = False
        self._blur_timer = QTimer(self)
        self._blur_timer.setInterval(220)
        self._blur_timer.timeout.connect(self._refresh_blur)
        if QApplication.platformName() == "windows" and self.windowHandle():
            self._blur_ok = glass.exclude_from_capture(int(self.winId()))
            self._apply_capture_setting()
        if self._blur_ok and self._blur_wanted():
            self._blur_timer.start()

    def _blur_wanted(self):
        return bool(self.config.get("glass_blur", True)) and not self.config.get("eco_mode", False)

    def _apply_capture_setting(self):
        """Excluded from captures while the blur is on (it needs that) or when asked to hide."""
        from services import glass
        if QApplication.platformName() != "windows" or not self.windowHandle():
            return
        on = bool(self._blur_wanted() or self.config.get("hide_from_capture", False))
        glass.set_capture_excluded(int(self.winId()), on)

    def _refresh_blur(self):
        from services import glass
        if (not self.isVisible() or not self._blur_wanted()
                or self._body.height() < 14 or self.config.get("glass_material", "frosted") == "solid"):
            return
        g = self.body_global()
        pm = glass.grab_behind(QRect(g.x(), g.y(), max(1, g.width()), max(1, g.height())))
        if pm is not None:
            self._blur_pixmap = glass.frosted(pm)
            self.update()

    def _on_album_art(self, pixmap):
        from services import glass
        self._album_color = glass.average_color(pixmap) if pixmap is not None else None
        self.update()
