import time

from PyQt6.QtWidgets import QHBoxLayout, QVBoxLayout

from i18n import rtl, tr
from modules.base import Module
from services import windows_shell
from services.github_service import KINDS, parse_repo
from ui.widgets import LEFT, RIGHT, Button, Card, Elided, Field, Scroll, Segmented, Tile, ago, empty_state, label

ICONS = {"pulls": "github", "issues": "issue", "commits": "commit", "releases": "tag"}


class GitHubModule(Module):
    id, title, icon = "github", "GitHub", "github"
    TINT = "accent2"

    def __init__(self, hub):
        super().__init__(hub)
        self.service, self.kind, self.open_repo = hub.github, "pulls", None
        head = QHBoxLayout()
        self.tabs = Segmented([("github", tr("Pull requests")), ("issue", tr("Issues")), ("commit", tr("Commits")), ("tag", tr("Releases"))])
        self.tabs.changed.connect(self._pick)
        self.updated = Elided("", "small")
        self.updated.setAlignment(LEFT if rtl() else RIGHT)
        self.reload = Button(icon="sync", tip=tr("Refresh"), size=32, kind="ghost", icon_size=15)
        self.reload.clicked.connect(self.service.refresh)
        head.addWidget(self.tabs)
        head.addSpacing(12)
        head.addWidget(self.updated, 1)
        head.addWidget(self.reload)
        self.box.addLayout(head)
        self.list = Scroll(spacing=6)
        self.box.addWidget(self.list, 1)
        self.field = Field(tr("Follow a repository: owner/name"), "plus")
        self.field.submitted.connect(self._follow)
        self.box.addWidget(self.field)
        self.service.changed.connect(self.refresh)
        self.refresh()

    def content_height(self):
        repos = self.config.get("github_repos")
        rows = len(repos) + (min(6, len(self._rows(self.open_repo))) if self.open_repo in repos else 0)
        return min(330, 94 + rows * 60) if repos else 220

    def opened(self):
        if self.config.get("github_repos") and time.time() - self.service.updated > 300:
            self.service.refresh()
        self.refresh()

    def _pick(self, i):
        self.kind = KINDS[i]
        self.refresh()

    def _follow(self, text):
        repo, repos = parse_repo(text), self.config.get("github_repos")
        if not repo:
            self.updated.setText(tr("Write it as owner/name"))
        elif repo.lower() not in [r.lower() for r in repos]:
            self.field.edit.clear()
            self.service.set_repos(repos + [repo])

    def _rows(self, repo):
        return self.service.data.get(repo, {}).get(self.kind) or []

    def _toggle(self, repo):
        self.open_repo = None if self.open_repo == repo else repo
        self.refresh()

    def refresh(self):
        s, repos = self.service, self.config.get("github_repos")
        self.updated.setText(tr("Updating…") if s.loading else tr("Updated {ago}", ago=ago(time.time() - s.updated)) if s.updated and repos else "")
        self.list.clear()
        for repo in repos:
            rows, error = self._rows(repo), s.errors.get(repo)
            card = Card(horizontal=True, spacing=12, margins=(11, 7, 10, 7), clickable=True, radius=14)
            card.setFixedHeight(54)
            card.clicked.connect(lambda r=repo: self._toggle(r))
            card.box.addWidget(Tile(ICONS[self.kind], 34))
            col = QVBoxLayout()
            col.setSpacing(0)
            col.addWidget(Elided(repo, "strong"))
            text = error or (f"{rows[0]['ref']}  {rows[0]['title']}" if rows else
                             tr("Loading…") if self.kind not in s.data.get(repo, {}) else tr("Nothing open") if
                             self.kind in ("pulls", "issues") else tr("Nothing yet"))
            col.addWidget(Elided(text, "danger" if error else "small"))
            card.box.addLayout(col, 1)
            if rows and self.kind in ("pulls", "issues"):
                card.box.addWidget(label("30+" if len(rows) >= 30 else str(len(rows)), "strong"))
            for icon, tip, fn in (("right", tr("Open on GitHub"), lambda r=repo: windows_shell.open_url(f"https://github.com/{r}")),
                                  ("close", tr("Stop following"), lambda r=repo: s.set_repos([x for x in repos if x != r]))):
                b = Button(icon=icon, tip=tip, kind="ghost", size=30, icon_size=14)
                b.clicked.connect(lambda _=False, f=fn: f())
                card.box.addWidget(b)
            self.list.box.addWidget(card)
            if repo == self.open_repo:
                for r in rows:
                    line = Button(kind="ghost")
                    line.setFixedHeight(34)
                    line.setToolTip(r["title"])
                    inner = QHBoxLayout(line)
                    inner.setContentsMargins(58, 0, 14, 0)
                    inner.addWidget(label(r["ref"], "small"))
                    inner.addWidget(Elided(r["title"]), 1)
                    inner.addWidget(label(r["who"], "small"))
                    line.clicked.connect(lambda _=False, u=r["url"]: windows_shell.open_url(u))
                    self.list.box.addWidget(line)
        if repos:
            self.list.box.addStretch()
        else:
            self.list.box.addWidget(empty_state("github", tr("Follow your repositories"), tr(
                "Public ones need no account. Private ones use your GitHub CLI login.")))
        self.height_changed.emit()
