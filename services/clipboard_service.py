"""The last things you copied. Kept in memory only, and never what a password manager marks as secret."""
import time

from PyQt6.QtCore import QMimeData, QObject, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QGuiApplication, QPixmap

from config import ConfigManager
from i18n import tr

SECRET = ("ExcludeClipboardContentFromMonitorProcessing", "Clipboard Viewer Ignore")
LIMIT = 20
MAX_TEXT = 200_000


def is_secret(mime):
    for f in mime.formats():
        if any(s in f for s in SECRET):
            return True
        if "CanIncludeInClipboardHistory" in f:
            data = bytes(mime.data(f))
            if data and not any(data):
                return True
    return False


class ClipboardService(QObject):
    changed = pyqtSignal()

    def __init__(self, alerts):
        super().__init__()
        self.alerts, self.config = alerts, ConfigManager()
        self.items = []
        self._mute_until = 0.0
        self._settle = QTimer(self, singleShot=True, interval=120)
        self._settle.timeout.connect(self._read)

    def start(self):
        # Apps often write the clipboard several times in a row, so wait for the last one.
        QGuiApplication.clipboard().dataChanged.connect(self._settle.start)

    def _read(self):
        if not self.config.get("clipboard_enabled") or time.time() < self._mute_until:
            return
        mime = QGuiApplication.clipboard().mimeData()
        if mime is None or is_secret(mime):
            return
        files = [u.toLocalFile() for u in mime.urls() if u.isLocalFile()] if mime.hasUrls() else []
        if files:
            item = {"kind": "files", "files": files, "key": tuple(files)}
        elif mime.hasImage():
            pm = QPixmap.fromImage(QGuiApplication.clipboard().image())
            if pm.isNull():
                return
            item = {"kind": "image", "pixmap": pm, "key": (pm.width(), pm.height(), time.time())}
        elif mime.hasText() and mime.text().strip():
            text = mime.text()[:MAX_TEXT]
            item = {"kind": "text", "text": text, "key": text}
        else:
            return
        self.add(item)

    def add(self, item):
        item["time"] = time.time()
        self.items = [item] + [i for i in self.items if i["key"] != item["key"]][:LIMIT - 1]
        self.changed.emit()
        if self.config.get("clipboard_alerts"):
            title = {"text": tr("Copied"), "image": tr("Picture copied"), "files": tr("Files copied")}[item["kind"]]
            self.alerts.push(title, describe(item), "clipboard", None, "clipboard", duration=2.2, keep=False)

    def copy(self, item):
        self._mute_until = time.time() + .5
        cb = QGuiApplication.clipboard()
        if item["kind"] == "text":
            cb.setText(item["text"])
        elif item["kind"] == "image":
            cb.setPixmap(item["pixmap"])
        else:
            mime = QMimeData()
            mime.setUrls([QUrl.fromLocalFile(f) for f in item["files"]])
            cb.setMimeData(mime)

    def remove(self, item):
        self.items = [i for i in self.items if i is not item]
        self.changed.emit()

    def clear(self):
        self.items = []
        self.changed.emit()


def describe(item):
    if item["kind"] == "text":
        return " ".join(item["text"].split())[:160]
    if item["kind"] == "image":
        return f"{item['pixmap'].width()} × {item['pixmap'].height()}"
    names = [f.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1] for f in item["files"]]
    return names[0] if len(names) == 1 else f"{names[0]} and {len(names) - 1} more"
