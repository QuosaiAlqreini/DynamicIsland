"""Live Claude Code and Codex sessions, read from the transcripts both keep on this PC.

Nothing is sent anywhere. With the Claude Code integration on, hooks add the exact moment a session
starts, finishes or asks for permission.
"""
import json
import os
import shutil
import tempfile
import time
from collections import deque
from datetime import datetime, timedelta
from pathlib import Path

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from config import ConfigManager
from i18n import tr
from services import tasks
from services.local_api import PORT

WEEK = 7 * 86400
STALE = 10 * 60
HOOK_EVENTS = ["UserPromptSubmit", "PreToolUse", "PostToolUse", "PermissionRequest", "Notification", "Stop",
               "SessionEnd"]


def claude_home():
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def codex_home():
    return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")


def _stamp(text):
    try:
        return datetime.fromisoformat(str(text).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def _short(text, n=140):
    return " ".join(str(text or "").split())[:n]


def describe_tool(name, args):
    """What a tool call is doing, in a few words."""
    args = args if isinstance(args, dict) else {}
    path = args.get("file_path") or args.get("notebook_path") or args.get("path") or ""
    base = str(path).replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
    if name in ("Edit", "MultiEdit", "Write", "NotebookEdit"):
        return tr("Editing {name}", name=base) if base else tr("Editing files")
    if name == "Read":
        return tr("Reading {name}", name=base) if base else tr("Reading files")
    if name in ("Bash", "PowerShell", "shell", "exec_command"):
        cmd = args.get("command") or args.get("cmd") or ""
        cmd = " ".join(map(str, cmd)) if isinstance(cmd, list) else cmd
        return tr("Running {name}", name=_short(cmd, 80)) if cmd else tr("Running a command")
    if name in ("Grep", "Glob"):
        return tr("Searching {name}", name=_short(args.get("pattern"), 50))
    if name in ("WebSearch", "WebFetch"):
        return tr("Looking up {name}", name=_short(args.get("query") or args.get("url"), 60))
    if name in ("Task", "Agent"):
        return _short(args.get("description"), 60) or tr("Running a subagent")
    return tr("Using {name}", name=str(name or tr("a tool")).split("__")[-1])


class Transcript:
    """One JSONL file, read a piece at a time as it grows."""

    def __init__(self, path, kind, listed=True):
        self.path, self.kind, self.listed = Path(path), kind, listed
        self.offset = 0
        self.usage = {}  # message id -> (timestamp, input, output, cache read, cache write)
        self.id = self.path.stem
        self.cwd = self.prompt = self.model = self.reply = ""
        self.action, self.state = "", "done"
        self.last = self.turn_started = 0.0
        self.limits = {}
        self._codex_total = None

    def update(self):
        size = self.path.stat().st_size
        if size == self.offset:
            return False
        if size < self.offset:
            self.__init__(self.path, self.kind, self.listed)
        with open(self.path, "rb") as f:
            f.seek(self.offset)
            data = f.read()
        end = data.rfind(b"\n") + 1
        self.offset += end
        for line in data[:end].splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict):
                (self._claude if self.kind == "claude" else self._codex)(row)
        return end > 0

    def _claude(self, row):
        ts = _stamp(row.get("timestamp"))
        kind, msg = row.get("type"), row.get("message")
        if kind not in ("user", "assistant") or not isinstance(msg, dict):
            return
        content = msg.get("content")
        blocks = [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []
        if kind == "assistant":
            u = msg.get("usage")
            if isinstance(u, dict) and msg.get("id"):
                self.usage[msg["id"]] = (ts, *(int(u.get(k) or 0) for k in (
                    "input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")))
        if not self.listed or row.get("isSidechain"):
            return
        self.last = max(self.last, ts)
        self.cwd = row.get("cwd") or self.cwd
        if kind == "assistant":
            if msg.get("model") and not str(msg["model"]).startswith("<"):
                self.model = msg["model"]
            for b in blocks:
                if b.get("type") == "text" and b.get("text", "").strip():
                    self.reply, self.action = _short(b["text"]), tr("Writing")
                elif b.get("type") == "tool_use":
                    self.action = describe_tool(b.get("name"), b.get("input"))
            stop = msg.get("stop_reason")
            self.state = "done" if stop in ("end_turn", "stop_sequence", "max_tokens", "refusal") else "working"
        else:
            text = content if isinstance(content, str) else " ".join(
                b.get("text", "") for b in blocks if b.get("type") == "text")
            if text.startswith("[Request interrupted"):
                self.state = "done"
                return
            if any(b.get("type") == "tool_result" for b in blocks):
                self.state = "working"
            elif text.strip() and not text.lstrip().startswith("<") and not row.get("isMeta"):
                self.prompt, self.state, self.action, self.turn_started = _short(text), "working", tr("Thinking"), ts

    def _codex(self, row):
        ts = _stamp(row.get("timestamp"))
        p = row.get("payload")
        if not isinstance(p, dict):
            return
        self.last = max(self.last, ts)
        kind = p.get("type")
        if row.get("type") in ("session_meta", "turn_context"):
            self.cwd = p.get("cwd") or self.cwd
            self.model = p.get("model") or self.model
        elif row.get("type") == "response_item" and kind in ("function_call", "local_shell_call", "custom_tool_call"):
            args = p.get("arguments") or p.get("action") or {}
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except ValueError:
                    args = {}
            self.action = describe_tool(p.get("name") or "shell", args)
        elif row.get("type") == "event_msg":
            if kind == "user_message":
                self.prompt = _short(p.get("message"))
            if kind in ("user_message", "task_started"):
                self.state, self.action, self.turn_started = "working", tr("Thinking"), ts
            elif kind == "agent_message":
                self.reply = _short(p.get("message"))
            elif kind in ("task_complete", "turn_aborted"):
                self.state = "done"
            elif kind == "token_count":
                if isinstance(p.get("rate_limits"), dict):
                    self.limits = {**p["rate_limits"], "seen": ts}
                total = (p.get("info") or {}).get("total_token_usage")
                if isinstance(total, dict):
                    cur = [int(total.get(k) or 0) for k in ("input_tokens", "output_tokens", "cached_input_tokens")]
                    old = self._codex_total or [0, 0, 0]
                    d = [max(0, a - b) for a, b in zip(cur, old)]
                    self._codex_total = cur
                    if any(d):
                        self.usage[len(self.usage)] = (ts, max(0, d[0] - d[2]), d[1], d[2], 0)

    def session(self, now):
        state = self.state
        if state == "working" and now - self.last > STALE:
            state = "idle"
        return {"id": self.id, "kind": self.kind, "cwd": self.cwd, "prompt": self.prompt, "model": self.model,
                "project": self.cwd.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1] or tr("Session"),
                "action": self.action, "state": state, "since": self.turn_started or self.last, "last": self.last,
                "reply": self.reply}


class Scanner:
    """Runs on a worker thread, one scan at a time."""

    def __init__(self):
        self.files = {}

    def _find(self, now):
        root = claude_home() / "projects"
        found = [(p, "claude", True) for p in root.glob("*/*.jsonl")]
        found += [(p, "claude", False) for p in root.glob("*/*/**/*.jsonl")]
        found += [(p, "codex", True) for p in (codex_home() / "sessions").glob("**/rollout-*.jsonl")]
        for path, kind, listed in found:
            try:
                if now - path.stat().st_mtime < WEEK:
                    yield path, kind, listed
            except OSError:
                continue

    def scan(self, now=None):
        now = now or time.time()
        seen = set()
        for path, kind, listed in self._find(now):
            seen.add(path)
            t = self.files.setdefault(path, Transcript(path, kind, listed))
            try:
                t.update()
            except OSError:
                continue
        for path in set(self.files) - seen:
            del self.files[path]
        # "Ask AI" runs Claude Code in the temporary folder. Those chats are not sessions to watch.
        own = os.path.normcase(tempfile.gettempdir())
        sessions = [t.session(now) for t in self.files.values()
                    if t.listed and t.prompt and now - t.last < 86400 and os.path.normcase(t.cwd) != own]
        limits = max((t.limits for t in self.files.values() if t.limits), key=lambda x: x["seen"], default={})
        return {"sessions": sessions, "limits": limits,
                "usage": {k: self._usage(k, now) for k in ("claude", "codex")}}

    def _usage(self, kind, now):
        today = datetime.fromtimestamp(now).date()
        days = {today - timedelta(days=i): 0 for i in range(7)}
        out = {"today": 0, "responses": 0, "input": 0, "output": 0, "cache_read": 0, "cache_write": 0, "last_5h": 0}
        for t in self.files.values():
            if t.kind != kind:
                continue
            for ts, i, o, cr, cw in t.usage.values():
                day, total = datetime.fromtimestamp(ts).date(), i + o + cr + cw
                if day in days:
                    days[day] += total
                if now - ts < 5 * 3600:
                    out["last_5h"] += total
                if day == today:
                    out["today"] += total
                    out["responses"] += 1
                    out["input"] += i
                    out["output"] += o
                    out["cache_read"] += cr
                    out["cache_write"] += cw
        out["days"] = sorted(days.items())
        return out


class AgentsService(QObject):
    changed = pyqtSignal()

    def __init__(self, alerts):
        super().__init__()
        self.alerts, self.config = alerts, ConfigManager()
        self.scanner = Scanner()
        self.sessions, self.limits, self.usage = [], {}, {}
        self.permissions = deque()
        self.hooks = {}
        self._states = None
        self._busy = False
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.scan)

    def start(self):
        self.scan()
        self.timer.start(3000)

    def scan(self):
        if self._busy:
            return
        self._busy = True

        def failed(e):
            self._busy = False
            print(f"Agent scan failed: {e}")
        tasks.run(self.scanner.scan, self._scanned, failed)

    def _scanned(self, result):
        self._busy = False
        self.apply(result)

    def apply(self, result):
        self.limits, self.usage = result["limits"], result["usage"]
        waiting = {r.payload.get("session_id") for r in self.permissions}
        for s in result["sessions"]:
            hook = self.hooks.get(s["id"])
            if hook and hook["time"] >= s["last"] - 1:
                s["state"], s["action"] = hook["state"], hook["action"] or s["action"]
            if s["id"] in waiting:
                s["state"] = "waiting"
        rank = {"waiting": 0, "working": 1, "done": 2, "idle": 3}
        self.sessions = sorted(result["sessions"], key=lambda s: (rank[s["state"]], -s["last"]))
        states = {s["id"]: s["state"] for s in self.sessions}
        if self._states is not None and self.config.get("agent_alerts"):
            for s in self.sessions:
                if s["state"] == "done" and self._states.get(s["id"]) in ("working", "waiting"):
                    self.alerts.push(tr("{name} finished", name=s["project"]), s["reply"] or s["prompt"], "check", None, "agents")
        self._states = states
        self.changed.emit()

    def current(self):
        """The session worth showing on the closed island."""
        return next((s for s in self.sessions if s["state"] in ("waiting", "working")), None)

    def on_hook(self, p):
        sid, event = p.get("session_id"), p.get("hook_event_name")
        if not isinstance(sid, str):
            return
        if event == "SessionEnd":
            self.hooks.pop(sid, None)
            return self.scan()
        state, action = "working", ""
        if event == "UserPromptSubmit":
            action = tr("Thinking")
        elif event == "PreToolUse":
            action = describe_tool(p.get("tool_name"), p.get("tool_input"))
        elif event == "PostToolUse":
            # The tool ran, so a request for it that is still open was answered in the terminal.
            for r in [r for r in self.permissions if r.payload.get("session_id") == sid
                      and r.payload.get("tool_input") == p.get("tool_input")]:
                r.resolve(None)
        elif event == "Stop":
            state = "done"
        elif event == "Notification":
            return
        self.hooks[sid] = {"state": state, "action": action, "time": time.time()}
        self.scan()

    def add_permission(self, request):
        self.permissions.append(request)
        p = request.payload
        project = str(p.get("cwd") or "").replace("\\", "/").rstrip("/").rsplit("/", 1)[-1] or "Claude Code"
        self.alerts.push(tr("{name} needs your permission", name=project), describe_tool(p.get("tool_name"), p.get("tool_input")),
                         "warning", None, "agents", duration=12, permission=True)
        for s in self.sessions:
            if s["id"] == p.get("session_id"):
                s["state"] = "waiting"
        self.changed.emit()

    def drop_permission(self, request):
        if request in self.permissions:
            self.permissions.remove(request)
            self.changed.emit()
            self.scan()


# ---------------------------------------------------------------- Claude Code integration

HOOK_PATH = "/claude/hook"


def _is_ours(hook):
    url = hook.get("url", "") if isinstance(hook, dict) else ""
    return url.startswith("http://127.0.0.1:") and url.endswith(HOOK_PATH)


def _without_ours(settings):
    hooks = settings.get("hooks")
    if not isinstance(hooks, dict):
        return settings
    for event in list(hooks):
        groups = []
        for g in hooks[event] if isinstance(hooks[event], list) else []:
            if isinstance(g, dict) and isinstance(g.get("hooks"), list):
                kept = [h for h in g["hooks"] if not _is_ours(h)]
                if not kept and g["hooks"]:
                    continue
                g = {**g, "hooks": kept}
            groups.append(g)
        if groups:
            hooks[event] = groups
        else:
            del hooks[event]
    if not hooks:
        del settings["hooks"]
    return settings


def _read_settings(path):
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8-sig") or "{}")
    if not isinstance(data, dict):
        raise ValueError(f"{path} does not hold a JSON object")
    return data


def integration_enabled():
    try:
        hooks = _read_settings(claude_home() / "settings.json").get("hooks") or {}
        return any(_is_ours(h) for gs in hooks.values() for g in gs for h in g.get("hooks", []))
    except (OSError, ValueError, AttributeError, TypeError):
        return False


def set_integration(on, port=PORT):
    """Add or remove the hooks in Claude Code's settings. Writes a backup first; other hooks stay."""
    path = claude_home() / "settings.json"
    settings = _without_ours(_read_settings(path))
    if on:
        hooks = settings.setdefault("hooks", {})
        for event in HOOK_EVENTS:
            hook = {"type": "http", "url": f"http://127.0.0.1:{port}{HOOK_PATH}",
                    "timeout": 600 if event == "PermissionRequest" else 3}
            hooks.setdefault(event, []).append({"hooks": [hook]})
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        shutil.copy2(path, path.with_name(f"settings.json.island-{datetime.now():%Y%m%d-%H%M%S}.bak"))
    tmp = path.with_name("settings.json.island-tmp")
    tmp.write_text(json.dumps(settings, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)
