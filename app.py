import subprocess
import sys
from pathlib import Path

from PyQt6.QtCore import QLockFile, QRectF, Qt
from PyQt6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPixmap
from PyQt6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

import i18n
from config import CONFIG_DIR, ConfigManager
from hub import Hub
from island_window import DynamicIslandWindow
from services import tasks
from services.windows_shell import Hotkeys
from ui.find_overlay import Finder
from ui.settings_window import SettingsWindow
from ui.widgets import rounded


def app_icon():
    pm = QPixmap(64, 64)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    body = QRectF(3, 18, 58, 28)
    g = QLinearGradient(body.topLeft(), body.bottomLeft())
    g.setColorAt(0, QColor("#4a4f5b"))
    g.setColorAt(1, QColor("#14161a"))
    p.setPen(QColor("#8a909c"))
    p.setBrush(g)
    p.drawPath(rounded(body, 14))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#5fd0e6"))
    p.drawEllipse(QRectF(12, 26, 12, 12))
    p.end()
    return QIcon(pm)


def only_copy():
    """A lock held while the island runs, or None when another copy already holds it."""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    lock = QLockFile(str(CONFIG_DIR / "island.lock"))
    lock.setStaleLockTime(0)  # it is ours for as long as we run; a crashed copy's lock is still taken over
    if not lock.tryLock(3000) and lock.error() == QLockFile.LockError.LockFailedError:
        return None
    return lock


class App:
    def __init__(self, lock=None):
        self.lock = lock
        self.qt = QApplication(sys.argv)
        self.qt.setApplicationName("Dynamic Island for Windows")
        self.qt.setWindowIcon(app_icon())
        self.qt.setQuitOnLastWindowClosed(False)
        i18n.load(ConfigManager().get("language"))
        self.qt.setLayoutDirection(i18n.direction())
        tasks.init()
        self.restarting = False
        self.hub = Hub()
        self.island = DynamicIslandWindow(self.hub)
        self.finder = Finder()
        self.settings = None
        self.hub.settings_requested.connect(self.open_settings)
        self.hub.find_requested.connect(self.finder.open)
        self.hub.restart_requested.connect(self._restart)

        self.hub.hotkeys = self.hotkeys = Hotkeys()
        self.qt.installNativeEventFilter(self.hotkeys.filter)
        self.hotkeys.pressed.connect(self._hotkey)
        if self.hub.config.get("hotkeys_enabled"):
            self.hotkeys.register()

        self.tray = QSystemTrayIcon(app_icon(), self.qt)
        self.tray.setToolTip("Dynamic Island")
        self.menu = QMenu()
        self.menu.aboutToShow.connect(self._fill_menu)
        self._fill_menu()
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self._tray)
        self.qt.aboutToQuit.connect(self._quit)

    def _fill_menu(self):
        self.menu.clear()
        self.island.fill_menu(self.menu)

    def _tray(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.island.toggle()

    def _hotkey(self, name):
        actions = {"ask": self.island.open_ask, "find": self.finder.toggle, "toggle": self.island.toggle}
        if name in actions:
            actions[name]()

    def open_settings(self, page=""):
        if self.settings is None:
            self.settings = SettingsWindow(self.hub, page)
            self.settings.destroyed.connect(self._settings_closed)
        elif page:
            self.settings.list.setCurrentRow([k for k, _, _ in SettingsWindow.PAGES].index(page))
        self.settings.show()
        self.settings.raise_()
        self.settings.activateWindow()

    def _settings_closed(self):
        self.settings = None

    def _restart(self):
        self.restarting = True
        self.qt.quit()

    def _quit(self):
        self.hotkeys.unregister()
        self.hub.ai.stop()
        self.hub.api.stop()

    def run(self):
        self.island.show()
        self.tray.show()
        self.hub.start()
        code = self.qt.exec()
        if self.restarting:  # only now, so that the shortcuts and the port are free again
            self.tray.hide()
            if self.lock:
                self.lock.unlock()
            subprocess.Popen([sys.executable, str(Path(__file__).resolve())], cwd=Path(__file__).resolve().parent)
        return code


if __name__ == "__main__":
    running = only_copy()
    if running is None:
        sys.exit("Dynamic Island is already running. Close it first: right-click it and choose Quit.")
    sys.exit(App(running).run())
