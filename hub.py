"""Everything the modules share: the services, and requests to the window."""
import os
import shutil
import subprocess

from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtGui import QGuiApplication, QPixmap

from i18n import tr
from config import ConfigManager
from services import local_api, windows_shell
from services.activities import ActivityStore
from services.agents_service import AgentsService
from services.ai_service import AIService
from services.alerts import AlertCenter
from services.audio_service import AudioService
from services.bluetooth_service import BluetoothService
from services.calendar_service import CalendarService
from services.clipboard_service import ClipboardService
from services.github_service import GitHubService
from services.hydration_service import HydrationService
from services.lyrics_service import LyricsService
from services.media_service import MediaService
from services.system_service import SystemMonitorService
from services.taskbar_service import TaskbarService
from services.update_service import UpdateService
from services.weather_service import WeatherService

TEXT_LIMIT = 200_000


class Hub(QObject):
    open_requested = pyqtSignal(str)
    settings_requested = pyqtSignal(str)
    find_requested = pyqtSignal()
    ask_requested = pyqtSignal(str, object, object)  # name, text, pixmap
    shelve_requested = pyqtSignal(list)
    look_changed = pyqtSignal()
    modules_changed = pyqtSignal()
    restart_requested = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.config = ConfigManager()
        self.media_art = self.media_tint = None
        self.alerts = AlertCenter()
        self.activities = ActivityStore()
        self.media = MediaService()
        self.audio = AudioService()
        self.lyrics = LyricsService(self.media)
        self.system = SystemMonitorService(self.alerts)
        self.bluetooth = BluetoothService(self.alerts)
        self.updates = UpdateService(self.alerts)
        self.weather = WeatherService(self.alerts)
        self.calendar = CalendarService(self.alerts)
        self.github = GitHubService(self.alerts)
        self.clipboard = ClipboardService(self.alerts)
        self.hydration = HydrationService(self.alerts)
        self.agents = AgentsService(self.alerts)
        self.ai = AIService()
        self.taskbar = TaskbarService()
        self.api = local_api.LocalAPI(self.activities, self.alerts, self.agents, self.media)

    def start(self):
        for s in (self.media, self.audio, self.system, self.weather, self.calendar, self.github, self.clipboard,
                  self.hydration, self.agents, self.bluetooth, self.updates):
            s.start()
        if self.config.get("local_api_enabled"):
            self.api.start()

    def time_text(self, t):
        return t.strftime("%H:%M") if self.config.get("clock_24h") else t.strftime("%I:%M %p").lstrip("0")

    def copy_text(self, text):
        QGuiApplication.clipboard().setText(text)

    def open_project(self, folder):
        """Open a session's folder in VS Code, or in Explorer without it."""
        if not folder or not os.path.isdir(folder):
            return
        code = shutil.which("code")
        if code:
            subprocess.Popen([code, folder], **windows_shell.no_window())
        else:
            windows_shell.open_path(folder)

    def open_alert(self, alert):
        if alert.get("action"):
            windows_shell.open_url(alert["action"])
        elif str(alert.get("module")).startswith("settings:"):
            self.settings_requested.emit(alert["module"].split(":")[1])
        elif alert.get("module"):
            self.open_requested.emit(alert["module"])

    def shelve(self, paths):
        self.shelve_requested.emit(paths)

    def ask_about_file(self, path):
        name = os.path.basename(path)
        pm = QPixmap(path) if path.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif")) else QPixmap()
        if not pm.isNull():
            return self.ask_requested.emit(name, None, pm)
        text = f"The file is at {path}"
        try:
            with open(path, "rb") as f:
                data = f.read(TEXT_LIMIT)
            if b"\0" not in data:
                text = f"{name}:\n\n{data.decode('utf-8', 'replace')}"
        except OSError:
            pass
        self.ask_requested.emit(name, text, None)

    def ask_about_clip(self, item):
        if item["kind"] == "files":
            self.ask_about_file(item["files"][0])
        else:
            self.ask_requested.emit(tr("what you copied"), item.get("text"), item.get("pixmap"))
