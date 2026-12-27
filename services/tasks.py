"""Run blocking work on a thread and get the result back on the Qt thread."""
import threading
import traceback

from PyQt6.QtCore import QObject, Qt, pyqtSignal


class _Relay(QObject):
    call = pyqtSignal(object)

    def __init__(self):
        super().__init__()
        self.call.connect(lambda fn: fn(), Qt.ConnectionType.QueuedConnection)


_relay = None


def init():
    """Call once from the Qt thread."""
    global _relay
    _relay = _relay or _Relay()


def on_main(fn):
    """Queue fn on the Qt thread. Safe from any thread."""
    if _relay is not None:
        try:
            _relay.call.emit(fn)
        except RuntimeError:
            pass  # the app is closing


def run(work, done=None, failed=None):
    def body():
        try:
            result = work()
        except Exception as e:  # reported to the caller, or logged
            if failed:
                on_main(lambda err=e: failed(err))
            else:
                traceback.print_exc()
            return
        if done:
            on_main(lambda: done(result))

    t = threading.Thread(target=body, daemon=True)
    t.start()
    return t
