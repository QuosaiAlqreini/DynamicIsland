"""One conversation with the AI provider you picked: Gemini, Claude, OpenAI, Ollama, or the Claude Code
login on this PC (no API key)."""
import base64
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import requests
from PyQt6.QtCore import QBuffer, QIODevice, QObject, Qt, pyqtSignal
from PyQt6.QtGui import QGuiApplication

from config import ConfigManager
from services import tasks
from services.windows_shell import no_window

PROVIDERS = {
    "gemini": "Google Gemini", "claude": "Anthropic Claude", "openai": "OpenAI", "ollama": "Ollama (on this PC)",
    "local": "Claude Code (your login)",
}
KEYS = {"gemini": "gemini_api_key", "claude": "claude_api_key", "openai": "openai_api_key"}
STATUS_COLORS = {"Idle": "success", "Thinking": "accent", "Auditing": "accent2", "Ralph Loop": "warning",
                 "Seeing Screen": "accent2"}
SEE_SCREEN = ("Look at this screenshot of my screen. Say what matters in it. If there is code, an error or a design, "
              "explain it and tell me what to do next.")
CLIPBOARD = {"explain": "Explain this briefly and clearly:\n\n", "fix": "Find the problems in this code, then give the "
             "corrected version with a one-line reason for each change:\n\n"}
CLI_MISSING = "Claude Code was not found on this PC. Install it, then run `claude` once to sign in."


class AIError(Exception):
    pass


def find_claude():
    found = shutil.which("claude")
    if found:
        return found
    home = Path.home()
    for p in (home / ".local/bin/claude.exe", home / ".local/bin/claude", home / ".claude/local/claude.exe"):
        if p.exists():
            return str(p)
    return None


def jpeg(pixmap, limit=1568):
    if max(pixmap.width(), pixmap.height()) > limit:
        pixmap = pixmap.scaled(limit, limit, Qt.AspectRatioMode.KeepAspectRatio,
                               Qt.TransformationMode.SmoothTransformation)
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    pixmap.save(buf, "JPEG", 85)
    return bytes(buf.data())


def build_request(provider, config, history, prompt, image=None):
    """(url, headers, body) for an API provider. history: [(role, text)], role is "user" or "assistant"."""
    b64 = base64.b64encode(image).decode() if image else None
    model = config.get(f"{provider}_model")
    if provider == "gemini":
        parts = [{"text": prompt}] + ([{"inline_data": {"mime_type": "image/jpeg", "data": b64}}] if b64 else [])
        turns = [{"role": "model" if r == "assistant" else "user", "parts": [{"text": t}]} for r, t in history]
        return (f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                {"x-goog-api-key": config.get("gemini_api_key").strip()},
                {"contents": turns + [{"role": "user", "parts": parts}]})
    turns = [{"role": r, "content": t} for r, t in history]
    if provider == "claude":
        content = [{"type": "text", "text": prompt}]
        if b64:
            content.insert(0, {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": b64}})
        return ("https://api.anthropic.com/v1/messages",
                {"x-api-key": config.get("claude_api_key").strip(), "anthropic-version": "2023-06-01"},
                {"model": model, "max_tokens": 4096, "messages": turns + [{"role": "user", "content": content}]})
    if provider == "openai":
        content = [{"type": "text", "text": prompt}]
        if b64:
            content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}})
        return ("https://api.openai.com/v1/chat/completions",
                {"Authorization": f"Bearer {config.get('openai_api_key').strip()}"},
                {"model": model, "messages": turns + [{"role": "user", "content": content}]})
    message = {"role": "user", "content": prompt, **({"images": [b64]} if b64 else {})}
    return (config.get("ollama_url").rstrip("/") + "/api/chat", {},
            {"model": model, "messages": turns + [message], "stream": False})


def read_answer(provider, data):
    try:
        if provider == "gemini":
            text = "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"])
        elif provider == "claude":
            text = "".join(b["text"] for b in data["content"] if b.get("type") == "text")
        elif provider == "openai":
            text = data["choices"][0]["message"]["content"]
        else:
            text = data["message"]["content"]
    except (KeyError, IndexError, TypeError):
        text = ""
    if not text:
        raise AIError("The answer came back empty. The provider may have declined it.")
    return text


def error_text(r):
    try:
        e = r.json()
        e = e.get("error", e) if isinstance(e, dict) else e
        text = e.get("message") if isinstance(e, dict) else str(e)
    except ValueError:
        text = r.text
    return f"{(text or 'Request failed')[:300]} ({r.status_code})"


class AIService(QObject):
    status_changed = pyqtSignal(str, str)
    started = pyqtSignal(str)
    chunk = pyqtSignal(str)
    finished = pyqtSignal(str, str)  # title, text
    connection_tested = pyqtSignal(bool, str)

    def __init__(self):
        super().__init__()
        self.config = ConfigManager()
        self.current_status = "Idle"
        self.history = []
        self.busy = False
        self._cli_session = None
        self._process = None
        self._job = 0

    # ------------------------------------------------------------ asking

    def problem(self, provider=None):
        """What stops this provider from answering, or an empty string."""
        provider = provider or self.config.get("ai_provider")
        if provider == "local":
            return "" if find_claude() else CLI_MISSING
        if provider in KEYS and not str(self.config.get(KEYS[provider])).strip():
            return f"Add your {PROVIDERS[provider]} key in Settings to start." + (
                " Or pick Claude Code there: it is installed and needs no key." if find_claude() else "")
        return ""

    def _set_status(self, status):
        self.current_status = status
        self.status_changed.emit(status, STATUS_COLORS.get(status, "accent"))

    def ask(self, prompt, image=None, shown=None, status="Thinking"):
        prompt = (prompt or "").strip()
        if not prompt or self.busy:
            return
        self._begin(shown or prompt, status)
        problem = self.problem()
        if problem:
            return self._end(self._job, "Set up AI", problem)
        provider, job, history = self.config.get("ai_provider"), self._job, list(self.history[-12:])
        data = jpeg(image) if image is not None and not image.isNull() else None

        def work():
            if provider == "local":
                return self._ask_cli(job, prompt, data)
            url, headers, body = build_request(provider, self.config, history, prompt, data)
            r = requests.post(url, headers=headers, json=body, timeout=90)
            if not r.ok:
                raise AIError(error_text(r))
            return read_answer(provider, r.json())

        def done(text):
            if job == self._job:
                self.history += [("user", prompt), ("assistant", text)]
                self._end(job, PROVIDERS[provider], text)

        def failed(e):
            text = str(e) if isinstance(e, AIError) else f"Could not reach {PROVIDERS[provider]}. Check your connection."
            print(f"AI: {type(e).__name__}")
            self._end(job, "Something went wrong", text)
        tasks.run(work, done, failed)

    def _begin(self, shown, status):
        self._job += 1
        self.busy = True
        self._set_status(status)
        self.started.emit(shown)

    def _end(self, job, title, text):
        if job != self._job:
            return  # stopped or replaced
        self.busy, self._process = False, None
        self._set_status("Idle")
        self.finished.emit(title, text)

    def stop(self):
        if self.busy:
            process, job = self._process, self._job
            self._end(job, "Stopped", "")
            self._job += 1
            if process:
                process.kill()

    def reset(self):
        self.stop()
        self.history, self._cli_session = [], None

    def _ask_cli(self, job, prompt, image):
        """Run `claude -p` with read-only tools and hooks off, streaming the answer."""
        exe, shot = find_claude(), None
        if not exe:
            raise AIError(CLI_MISSING)
        if image:
            fd, shot = tempfile.mkstemp(prefix="island-", suffix=".jpg")
            with os.fdopen(fd, "wb") as f:
                f.write(image)
            prompt = f"Read the picture at {shot} first.\n\n{prompt}"
        cmd = [exe, "-p", "--output-format", "stream-json", "--include-partial-messages", "--verbose",
               "--tools", "Read,WebSearch", "--allowedTools", "Read,WebSearch",
               "--settings", '{"disableAllHooks":true}']
        if self._cli_session:
            cmd += ["--resume", self._cli_session]
        p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             encoding="utf-8", errors="replace", cwd=tempfile.gettempdir(), **no_window())
        if job != self._job:
            p.kill()
        self._process = p
        errors = []
        threading.Thread(target=lambda: errors.append(p.stderr.read()), daemon=True).start()
        result = None
        try:
            p.stdin.write(prompt)
            p.stdin.close()
            for line in p.stdout:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if row.get("type") == "stream_event":
                    delta = (row.get("event") or {}).get("delta") or {}
                    if delta.get("type") == "text_delta" and job == self._job:
                        self.chunk.emit(delta.get("text", ""))
                elif row.get("type") == "result":
                    result = row
            p.wait()
        except BrokenPipeError:
            pass
        finally:
            if shot:
                os.unlink(shot)
        if not result or result.get("is_error"):
            detail = (result or {}).get("result") or "".join(errors).strip()
            raise AIError(str(detail)[:300] or "Claude Code stopped without an answer.")
        self._cli_session = result.get("session_id")
        return result.get("result") or ""

    # ------------------------------------------------------------ shortcuts

    @staticmethod
    def capture_screen(screen=None):
        screen = screen or QGuiApplication.primaryScreen()
        return screen.grabWindow(0) if screen else None

    def analyze_screen(self, prompt="", screen=None):
        if not self.config.get("ai_vision_enabled"):
            self._begin("See my screen", "Seeing Screen")
            return self._end(self._job, "Screen capture is off", "Turn it on in Settings, under AI.")
        self.ask(prompt or SEE_SCREEN, self.capture_screen(screen), shown=prompt or "See my screen",
                 status="Seeing Screen")

    def process_clipboard(self, action="explain"):
        text = QGuiApplication.clipboard().text().strip()
        name = "Fix my clipboard" if action == "fix" else "Explain my clipboard"
        if not text:
            self._begin(name, "Thinking")
            return self._end(self._job, "Nothing copied", "Copy some text or code first, then try again.")
        self.ask(CLIPBOARD[action] + text[:20000], shown=name)

    def _run_tool(self, name, status, cmd, timeout, empty):
        if self.busy:
            return
        self._begin(name, status)
        job = self._job

        def work():
            r = subprocess.run(cmd, cwd=Path(__file__).resolve().parent.parent, capture_output=True, timeout=timeout,
                               encoding="utf-8", errors="replace", **no_window())
            return (r.stdout or r.stderr).strip() or f"{empty} (exit code {r.returncode})"

        def failed(e):
            text = {FileNotFoundError: f"{cmd[0]} is not installed on this PC.",
                    subprocess.TimeoutExpired: f"Still not done after {timeout // 60} minutes, so it was stopped."}
            self._end(job, name, text.get(type(e), str(e)))
        tasks.run(work, lambda out: self._end(job, name, out[-6000:]), failed)

    def run_coderabbit_review(self):
        local = Path.home() / "AppData/Local/Programs/coderabbit/coderabbit.exe"
        exe = shutil.which("coderabbit") or (str(local) if local.exists() else "coderabbit")
        self._run_tool("CodeRabbit review", "Auditing", [exe, "review", "--agent"], 600, "The review printed nothing")

    def run_ralph_loop(self):
        self._run_tool("Ralph loop", "Ralph Loop", [
            "powershell", "-ExecutionPolicy", "Bypass", "-File", ".\\ralph.ps1", "-MaxIterations", "3"], 1800,
            "The loop printed nothing")

    # ------------------------------------------------------------ settings

    def test_connection(self, provider):
        problem = self.problem(provider)
        if problem:
            return self.connection_tested.emit(False, problem)

        def work():
            t0 = time.time()
            if provider == "local":
                r = subprocess.run([find_claude(), "--version"], capture_output=True, text=True, timeout=20,
                                   **no_window())
                return f"Found {r.stdout.strip()}"
            url, headers, body = build_request(provider, self.config, [], "Reply with OK.")
            r = requests.post(url, headers=headers, json=body, timeout=60)
            if not r.ok:
                raise AIError(error_text(r))
            return f"Connected. Answered in {time.time() - t0:.1f}s"

        def failed(e):
            self.connection_tested.emit(False, str(e) if isinstance(e, AIError) else f"Could not reach {PROVIDERS[provider]}")
        tasks.run(work, lambda m: self.connection_tested.emit(True, m), failed)
