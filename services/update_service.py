"""Looks for a newer version on GitHub and installs it.

The version is APP_VERSION in the main branch's config.py, so raising that number there publishes an update.
A copy made with git is fast-forwarded. A downloaded copy gets its files replaced, after a backup.
Neither happens when the copy has changes of its own.
"""
import io
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import requests
from PyQt6.QtCore import QObject, QTimer, pyqtSignal

import config
from config import APP_VERSION, ConfigManager
from i18n import tr
from services import tasks, windows_shell

REPO = "QuosaiAlqreini/DynamicIsland"
BRANCH = "main"
ROOT = Path(__file__).resolve().parent.parent
MAX_DOWNLOAD = 60 * 1024 * 1024
CHECK_EVERY = 12 * 3600 * 1000


class UpdateError(Exception):
    """The message is shown to the person."""


def parse_version(text):
    return tuple(int(n) for n in re.findall(r"\d+", text or "")[:3])


def version_in(source):
    m = re.search(r'^APP_VERSION\s*=\s*"([\d.]+)"', source, re.M)
    return m.group(1) if m else ""


def is_newer(a, b):
    return bool(parse_version(a)) and parse_version(a) > parse_version(b)


def fetch_latest():
    r = requests.get(f"https://raw.githubusercontent.com/{REPO}/{BRANCH}/config.py", timeout=15)
    r.raise_for_status()
    return version_in(r.text)


def install_packages(requirements):
    """Before any file changes, so that a failure here leaves the old version working."""
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / "requirements.txt"
        f.write_text(requirements, encoding="utf-8")
        r = subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "-q", "-r", str(f)],
                           capture_output=True, text=True, errors="replace", timeout=900, **windows_shell.no_window())
    if r.returncode:
        print(r.stderr)
        raise UpdateError(tr("The packages of the new version could not be installed. Nothing was changed."))


def _git(root, *args):
    r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=300, **windows_shell.no_window())
    if r.returncode:
        print(r.stderr)
        raise UpdateError(tr("Git could not update this copy. Run git pull in its folder to see why."))
    return r.stdout.strip()


def update_git(root, source=f"https://github.com/{REPO}.git", packages=install_packages):
    if not shutil.which("git"):
        raise UpdateError(tr("Install Git to update this copy."))
    if _git(root, "rev-parse", "--abbrev-ref", "HEAD") != BRANCH:
        raise UpdateError(tr("This copy is on another Git branch. Switch to {branch} to update it.", branch=BRANCH))
    if _git(root, "status", "--porcelain", "--untracked-files=no"):
        raise UpdateError(tr("This copy has changes of its own, so it was left alone. Commit or undo them first."))
    _git(root, "fetch", source, BRANCH)
    target = _git(root, "rev-parse", "FETCH_HEAD")
    if _git(root, "rev-list", "--count", f"{target}..HEAD") != "0":
        raise UpdateError(tr("This copy has changes of its own, so it was left alone. Commit or undo them first."))
    packages(_git(root, "show", f"{target}:requirements.txt"))
    _git(root, "merge", "--ff-only", target)


def download():
    with requests.get(f"https://codeload.github.com/{REPO}/zip/refs/heads/{BRANCH}", timeout=30, stream=True) as r:
        r.raise_for_status()
        data = bytearray()
        for part in r.iter_content(1 << 16):
            data += part
            if len(data) > MAX_DOWNLOAD:
                raise UpdateError(tr("The download is broken. Try again later."))
    return bytes(data)


def update_files(root, data, packages=install_packages):
    """data: the zip that GitHub makes of the branch, with everything inside one folder."""
    backup = config.CONFIG_DIR / f"backup-{APP_VERSION}"
    with tempfile.TemporaryDirectory() as tmp:
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                z.extractall(tmp)
            new = next(p for p in Path(tmp).iterdir() if p.is_dir())
            files = [p.relative_to(new) for p in new.rglob("*") if p.is_file()]
            for p in files:
                if p.suffix == ".py":
                    compile((new / p).read_bytes(), str(p), "exec")
            requirements = (new / "requirements.txt").read_text(encoding="utf-8")
            if not (new / "app.py").exists():
                raise ValueError("no app.py")
        except (zipfile.BadZipFile, StopIteration, OSError, ValueError, SyntaxError) as e:
            raise UpdateError(tr("The download is broken. Try again later.")) from e
        packages(requirements)
        shutil.rmtree(backup, ignore_errors=True)
        done = []
        try:
            for p in files:
                old = root / p
                if old.exists():
                    (backup / p).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(old, backup / p)
                old.parent.mkdir(parents=True, exist_ok=True)
                done.append(p)
                shutil.copy2(new / p, old)
        except OSError as e:
            for p in done:
                if (backup / p).exists():
                    shutil.copy2(backup / p, root / p)
                else:
                    (root / p).unlink(missing_ok=True)
            raise UpdateError(tr("The files could not be replaced, so the old version was put back.")) from e


def install(root=ROOT):
    if (root / ".git").exists():
        update_git(root)
    else:
        update_files(root, download())


class UpdateService(QObject):
    changed = pyqtSignal()

    def __init__(self, alerts):
        super().__init__()
        self.alerts, self.config = alerts, ConfigManager()
        self.state = "idle"  # idle, checking, current, available, installing, ready, error
        self.latest = self.error = ""
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._scheduled)

    def start(self):
        QTimer.singleShot(20000, self._scheduled)
        self.timer.start(CHECK_EVERY)

    def _scheduled(self):
        if self.config.get("update_check"):
            self.check(quiet=True)

    def _set(self, state, error=""):
        self.state, self.error = state, error
        self.changed.emit()

    def check(self, quiet=False):
        """quiet: nobody is waiting, so failures stay silent and a new version gets an alert."""
        if self.state in ("checking", "installing", "ready"):
            return
        self._set("checking")
        tasks.run(fetch_latest, lambda v: self._checked(v, quiet), lambda e: self._set(
            "idle" if quiet else "error", "" if quiet else tr("GitHub could not be reached. Check your connection.")))

    def _checked(self, version, quiet):
        self.latest = version
        if not is_newer(version, APP_VERSION):
            return self._set("current")
        self._set("available")
        if quiet and self.config.get("update_auto"):
            self.install(quiet=True)
        elif quiet and self.config.get("update_seen") != version:
            self.config.set("update_seen", version)
            self.alerts.push(tr("Version {v} is available", v=version), tr("Click to see it"), "download", "accent",
                             "settings:about", duration=8)

    def install(self, quiet=False):
        if self.state in ("checking", "installing", "ready"):
            return
        self._set("installing")
        tasks.run(install, lambda _: self._installed(quiet), self._failed)

    def _installed(self, quiet):
        self._set("ready")
        if quiet:
            self.alerts.push(tr("Updated to {v}", v=self.latest), tr("It starts the next time you open the island"),
                             "check", "success", "settings:about")

    def _failed(self, e):
        if not isinstance(e, UpdateError):
            print(f"Update: {e}")
        self._set("error", str(e) if isinstance(e, UpdateError) else tr("The update failed. Try again later."))
