"""Issues, pull requests, commits and releases of the repositories you follow."""
import os
import re
import shutil
import subprocess
import time

import requests
from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from config import ConfigManager
from i18n import tr
from services import tasks
from services.windows_shell import no_window

KINDS = ("pulls", "issues", "commits", "releases")
WORDS = {"pulls": "New pull request", "issues": "New issue", "commits": "New commit", "releases": "New release"}
_REPO = re.compile(r"^(?:https?://github\.com/)?([\w.-]+)/([\w.-]+?)(?:\.git)?/?$")


def parse_repo(text):
    m = _REPO.match(text.strip())
    return f"{m[1]}/{m[2]}" if m else None


def find_token():
    """The login GitHub CLI already has. The island never stores it."""
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    gh = shutil.which("gh")
    if token or not gh:
        return token or ""
    try:
        r = subprocess.run([gh, "auth", "token"], capture_output=True, text=True, timeout=8, **no_window())
        return r.stdout.strip() if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def shape(kind, rows):
    out = []
    for r in rows:
        if kind == "commits":
            c = r["commit"]
            out.append({"id": r["sha"], "title": c["message"].split("\n")[0], "ref": r["sha"][:7], "url": r["html_url"],
                        "who": (c.get("author") or {}).get("name", ""), "at": (c.get("committer") or {}).get("date")})
        elif kind == "releases":
            out.append({"id": r["id"], "title": r.get("name") or r["tag_name"], "ref": r["tag_name"],
                        "url": r["html_url"], "who": "", "at": r.get("published_at")})
        elif kind == "pulls" or "pull_request" not in r:  # the issues list holds pull requests too
            out.append({"id": r["id"], "title": r["title"], "ref": f"#{r['number']}", "url": r["html_url"],
                        "who": (r.get("user") or {}).get("login", ""), "at": r["created_at"]})
    return out


class GitHubService(QObject):
    changed = pyqtSignal()

    def __init__(self, alerts):
        super().__init__()
        self.alerts, self.config = alerts, ConfigManager()
        self.data, self.errors = {}, {}
        self.updated, self.loading, self.signed_in = 0.0, False, False
        self._etags = {}
        self._token = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)

    def start(self):
        self.refresh()

    def set_repos(self, repos):
        self.config.set("github_repos", repos)
        self.data = {k: v for k, v in self.data.items() if k in repos}
        self.errors = {k: v for k, v in self.errors.items() if k in repos}
        self.changed.emit()
        self.refresh()

    def refresh(self):
        repos = list(self.config.get("github_repos"))
        if not repos or self.loading:
            return
        self.loading = True
        self.changed.emit()
        tasks.run(lambda: self._fetch(repos), self._done, self._failed)

    def _failed(self, e):
        self.loading = False
        print(f"GitHub: {e}")
        self.changed.emit()

    def _fetch(self, repos):
        if self._token is None:
            self._token = find_token()
        out, errors = {}, {}
        for repo in repos:
            out[repo] = {}
            for kind in KINDS:
                try:
                    out[repo][kind] = self._get(repo, kind)
                except (requests.RequestException, ValueError, KeyError) as e:
                    errors[repo] = str(e) if isinstance(e, ValueError) else tr("Could not reach GitHub")
                    break
        return out, errors

    def _get(self, repo, kind):
        """The newest items, or None when nothing changed since the last time."""
        url = f"https://api.github.com/repos/{repo}/{kind}"
        head = {"Accept": "application/vnd.github+json"}
        if self._token:
            head["Authorization"] = f"Bearer {self._token}"
        if url in self._etags and kind in self.data.get(repo, {}):
            head["If-None-Match"] = self._etags[url]
        r = requests.get(url, headers=head, params={"per_page": 30}, timeout=12)
        if r.status_code == 304:
            return None
        if r.status_code == 404:
            raise ValueError(tr("Not found, or private and GitHub CLI is not signed in"))
        if r.status_code in (403, 429):
            raise ValueError(tr("GitHub's hourly limit is reached. Sign in with GitHub CLI to raise it"))
        if r.status_code == 409 or (r.status_code == 410 and kind == "issues"):
            return []  # an empty repository, or one with issues turned off
        r.raise_for_status()
        self._etags[url] = r.headers.get("ETag", "")
        return shape(kind, r.json())

    def _done(self, result):
        fetched, self.errors = result
        self.loading, self.signed_in = False, bool(self._token)
        repos = self.config.get("github_repos")
        for repo, kinds in fetched.items():
            if repo not in repos:
                continue
            store = self.data.setdefault(repo, {})
            for kind, rows in kinds.items():
                if rows is None:
                    continue
                old = store.get(kind)
                store[kind] = rows
                if old is not None and self.config.get("github_alerts"):
                    self._announce(repo, kind, old, rows)
        self.updated = time.time()
        # Without a login GitHub allows 60 requests an hour, so spread them.
        minutes = 5 if self._token else max(15, len(repos) * len(KINDS) * 60 // 50)
        self.timer.start(minutes * 60 * 1000)
        self.changed.emit()

    def _announce(self, repo, kind, old, rows):
        known = {r["id"] for r in old}
        newest = max((r["at"] or "" for r in old), default="")
        fresh = [r for r in rows if r["id"] not in known and (r["at"] or "") > newest]
        if fresh:
            more = " " + tr("and {n} more", n=len(fresh) - 1) if len(fresh) > 1 else ""
            icon = {"pulls": "github", "issues": "issue", "commits": "commit", "releases": "tag"}[kind]
            self.alerts.push(tr("{what} in {repo}", what=tr(WORDS[kind]), repo=repo), f"{fresh[0]['ref']} {fresh[0]['title']}{more}", icon, None,
                             "github", fresh[0]["url"])
