import io
import subprocess
import zipfile

import pytest

import config
from services import update_service as u


def git(folder, *args):
    subprocess.run(["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@example.com",
                    "-c", "commit.gpgsign=false", *args], check=True, capture_output=True)


def commit(folder, version):
    (folder / "config.py").write_text(f'APP_VERSION = "{version}"\n')
    git(folder, "add", "-A")
    git(folder, "commit", "-m", version)


@pytest.fixture
def copies(tmp_path):
    """The project on "GitHub", one version ahead of a clone of it."""
    origin, clone = tmp_path / "origin", tmp_path / "clone"
    origin.mkdir()
    git(origin, "init", "-b", "main")
    (origin / "requirements.txt").write_text("PyQt6\n")
    commit(origin, "2.1.0")
    subprocess.run(["git", "clone", "-q", str(origin), str(clone)], check=True)
    commit(origin, "2.2.0")
    return origin, clone


def test_versions():
    assert u.is_newer("2.10.0", "2.9.1") and u.is_newer("2.1.1", "2.1")
    assert not u.is_newer("2.1.0", "2.1.0") and not u.is_newer("2.0.9", "2.1.0") and not u.is_newer("", "2.1.0")
    source = (u.ROOT / "config.py").read_text(encoding="utf-8")
    assert u.version_in(source) == config.APP_VERSION  # the line has to stay readable for older copies


def test_a_clone_is_fast_forwarded_after_its_packages(copies):
    origin, clone = copies
    seen = []
    u.update_git(clone, str(origin), lambda text: seen.append((text, (clone / "config.py").read_text())))
    assert "2.2.0" in (clone / "config.py").read_text()
    assert seen[0][0] == "PyQt6" and "2.1.0" in seen[0][1]


def test_a_clone_with_changes_or_on_another_branch_is_left_alone(copies):
    origin, clone = copies

    def refused():
        with pytest.raises(u.UpdateError):
            u.update_git(clone, str(origin), lambda text: None)
    (clone / "config.py").write_text("mine")
    refused()
    assert (clone / "config.py").read_text() == "mine"
    git(clone, "commit", "-am", "mine")
    refused()
    git(clone, "reset", "--hard", "HEAD~1")
    git(clone, "checkout", "-b", "other")
    refused()
    assert "2.1.0" in (clone / "config.py").read_text()


def make_zip(files):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as z:
        for name, text in files.items():
            z.writestr(f"DynamicIsland-main/{name}", text)
    return data.getvalue()


NEW = {"app.py": "new = 1\n", "requirements.txt": "PyQt6\n", "ui/fresh.py": "x = 1\n"}


@pytest.fixture
def folder(tmp_path):
    f = tmp_path / "app"
    f.mkdir()
    (f / "app.py").write_text("old")
    (f / "mine.txt").write_text("mine")
    return f


def test_a_downloaded_copy_is_replaced_after_a_backup(folder):
    u.update_files(folder, make_zip(NEW), lambda text: None)
    assert (folder / "app.py").read_text() == NEW["app.py"] and (folder / "ui" / "fresh.py").exists()
    assert (folder / "mine.txt").read_text() == "mine"
    assert (config.CONFIG_DIR / f"backup-{config.APP_VERSION}" / "app.py").read_text() == "old"


@pytest.mark.parametrize("data", [b"not a zip", make_zip({}), make_zip({"requirements.txt": ""}),
                                  make_zip({**NEW, "app.py": "def ("})])
def test_a_broken_download_changes_nothing(folder, data):
    with pytest.raises(u.UpdateError):
        u.update_files(folder, data, lambda text: None)
    assert (folder / "app.py").read_text() == "old" and not (folder / "ui").exists()


def test_a_failed_copy_puts_the_old_files_back(folder, monkeypatch):
    real = u.shutil.copy2

    def copy(a, b):
        if str(b).endswith("fresh.py") and "backup" not in str(b):
            raise PermissionError("locked")
        return real(a, b)
    monkeypatch.setattr(u.shutil, "copy2", copy)
    with pytest.raises(u.UpdateError):
        u.update_files(folder, make_zip(NEW), lambda text: None)
    assert (folder / "app.py").read_text() == "old"


def test_a_new_version_is_announced_once_and_opens_settings(island, spin, monkeypatch):
    hub, pages = island.hub, []
    hub.settings_requested.connect(pages.append)
    monkeypatch.setattr(u, "fetch_latest", lambda: "99.0.0")
    for _ in range(2):
        hub.updates.state = "idle"
        hub.updates.check(quiet=True)
        assert spin(lambda: hub.updates.state == "available")
    found = [a for a in hub.alerts.history if "99.0.0" in a["title"]]
    assert len(found) == 1
    island.expand()  # hovering it must not look for a module called "settings:about"
    assert island.current in island.modules
    hub.open_alert(found[0])
    assert pages == ["about"]


def test_updates_install_alone_only_when_asked(island, spin, monkeypatch):
    ran = []
    monkeypatch.setattr(u, "fetch_latest", lambda: "99.0.0")
    monkeypatch.setattr(u, "install", lambda: ran.append(1))
    s = island.hub.updates
    s.check(quiet=True)
    assert spin(lambda: s.state == "available") and not ran
    s.config.set("update_auto", True)
    s.state = "idle"
    s.check(quiet=True)
    assert spin(lambda: s.state == "ready") and ran == [1]
