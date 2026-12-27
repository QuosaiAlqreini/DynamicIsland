import os
import sys
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config  # noqa: E402


@pytest.fixture(scope="session")
def app():
    from PyQt6.QtWidgets import QApplication
    from services import tasks
    a = QApplication.instance() or QApplication([])
    tasks.init()
    return a


@pytest.fixture(autouse=True)
def clean(tmp_path, monkeypatch):
    """Every test gets its own settings and its own Claude Code and Codex folders."""
    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path / "island")
    monkeypatch.setattr(config, "CONFIG_FILE", tmp_path / "island" / "config.json")
    monkeypatch.setattr(config.ConfigManager, "_instance", None)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex"))


@pytest.fixture
def spin(app):
    import time

    def until(check, seconds=5):
        end = time.time() + seconds
        while time.time() < end:
            app.processEvents()
            if check():
                return True
            time.sleep(.01)
        return False
    return until


@pytest.fixture
def island(app):
    from hub import Hub
    from island_window import DynamicIslandWindow
    hub = Hub()
    w = DynamicIslandWindow(hub)
    w.poll.stop()  # the pointer of the test machine must not open it
    w.show()
    yield w
    hub.api.stop()
    w.close()
    w.deleteLater()
