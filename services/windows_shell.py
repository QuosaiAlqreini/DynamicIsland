"""The few Win32 calls the island needs. On other systems they do nothing, so the UI still runs."""
import ctypes
import os
import subprocess
import sys
from pathlib import Path

from PyQt6.QtCore import QAbstractNativeEventFilter, QObject, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices

IS_WINDOWS = sys.platform == "win32"
if IS_WINDOWS:
    import winreg
    from ctypes import wintypes
    # A private handle: argtypes set here do not leak into other users of windll.user32.
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.IsZoomed.argtypes = [wintypes.HWND]
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.MonitorFromWindow.restype = wintypes.HMONITOR
    user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.c_void_p]
    user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
    user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                    ("dwFlags", wintypes.DWORD)]

GWL_EXSTYLE, WS_EX_TRANSPARENT = -20, 0x20
GWL_STYLE, WS_FRAME = -16, 0x00C40000  # caption or sizing border
WM_HOTKEY = 0x0312
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_NOREPEAT = 1, 2, 4, 0x4000


def set_click_through(hwnd, on):
    """Let clicks on the shadow and the empty area around the island reach the window behind."""
    if not IS_WINDOWS:
        return
    style = user32.GetWindowLongPtrW(int(hwnd), GWL_EXSTYLE)
    wanted = style | WS_EX_TRANSPARENT if on else style & ~WS_EX_TRANSPARENT
    if wanted != style:
        user32.SetWindowLongPtrW(int(hwnd), GWL_EXSTYLE, wanted)


def fullscreen_on_monitor_of(hwnd):
    """True when the window in front covers the whole monitor that the island is on."""
    if not IS_WINDOWS:
        return False
    front = user32.GetForegroundWindow()
    if not front or front == int(hwnd):
        return False
    monitor = user32.MonitorFromWindow(front, 2)
    if monitor != user32.MonitorFromWindow(int(hwnd), 2):
        return False
    name = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(front, name, 64)
    if name.value in ("Progman", "WorkerW", "Shell_TrayWnd", "XamlExplorerHostIslandWindow"):
        return False
    # A maximized window also covers the monitor while the taskbar hides itself. It still has its frame, though.
    if user32.IsZoomed(front) and user32.GetWindowLongPtrW(front, GWL_STYLE) & WS_FRAME:
        return False
    rect, info = wintypes.RECT(), MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
    if not user32.GetWindowRect(front, ctypes.byref(rect)) or not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        return False
    m = info.rcMonitor
    return rect.left <= m.left and rect.top <= m.top and rect.right >= m.right and rect.bottom >= m.bottom


def media_key(name):
    if IS_WINDOWS:
        vk = {"next": 0xB0, "prev": 0xB1, "toggle": 0xB3}[name]
        user32.keybd_event(vk, 0, 0, 0)
        user32.keybd_event(vk, 0, 2, 0)


class _MessageFilter(QAbstractNativeEventFilter):
    """Separate from Hotkeys, because PyQt cannot build one object from two Qt classes."""

    def __init__(self, on_hotkey):
        super().__init__()
        self.on_hotkey = on_hotkey

    def nativeEventFilter(self, event_type, message):
        if IS_WINDOWS and event_type in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == WM_HOTKEY and self.on_hotkey(msg.wParam):
                return True, 0
        return False, 0


class Hotkeys(QObject):
    pressed = pyqtSignal(str)
    # Each action tries its combinations in order, in case another app already took one.
    KEYS = {
        "ask": [("Ctrl+Alt+Space", MOD_CONTROL | MOD_ALT, 0x20), ("Ctrl+Shift+Space", MOD_CONTROL | MOD_SHIFT, 0x20)],
        "find": [("Ctrl+Alt+F", MOD_CONTROL | MOD_ALT, 0x46)],
        "toggle": [("Ctrl+Alt+I", MOD_CONTROL | MOD_ALT, 0x49)],
    }

    def __init__(self):
        super().__init__()
        self.filter = _MessageFilter(self._hit)
        self.active = {}
        self._ids = {}

    def register(self):
        if not IS_WINDOWS or self._ids:
            return
        for n, (action, choices) in enumerate(self.KEYS.items(), start=0x1D01):
            for text, mods, vk in choices:
                if user32.RegisterHotKey(None, n, mods | MOD_NOREPEAT, vk):
                    self._ids[n], self.active[action] = action, text
                    break

    def unregister(self):
        for n in self._ids:
            user32.UnregisterHotKey(None, n)
        self._ids, self.active = {}, {}

    def _hit(self, n):
        if n not in self._ids:
            return False
        QTimer.singleShot(0, lambda: self.pressed.emit(self._ids.get(n, "")))
        return True


RUN_KEY, RUN_NAME = r"Software\Microsoft\Windows\CurrentVersion\Run", "DynamicIsland"


def autostart_enabled():
    if not IS_WINDOWS:
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            return bool(winreg.QueryValueEx(k, RUN_NAME)[0])
    except OSError:
        return False


def set_autostart(on):
    if not IS_WINDOWS:
        return
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            exe = Path(sys.executable).with_name("pythonw.exe")
            exe = exe if exe.exists() else Path(sys.executable)
            app = Path(__file__).resolve().parent.parent / "app.py"
            winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, f'"{exe}" "{app}"')
        else:
            try:
                winreg.DeleteValue(k, RUN_NAME)
            except FileNotFoundError:
                pass


def open_path(path):
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


def open_url(url):
    if str(url).startswith(("https://", "http://")):
        QDesktopServices.openUrl(QUrl(url))


def launch(target):
    """Start a Windows tool by name or by ms-xxx: address."""
    if IS_WINDOWS:
        try:
            os.startfile(target)
        except OSError as e:
            print(f"Could not start {target}: {e}")


def no_window():
    """Keyword arguments that keep a console from flashing when a command runs."""
    return {"creationflags": subprocess.CREATE_NO_WINDOW} if IS_WINDOWS else {}
