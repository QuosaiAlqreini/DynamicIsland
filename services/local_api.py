"""A small HTTP server on 127.0.0.1 for scripts, builds and Claude Code hooks.

Any web page can send requests to localhost, so requests that come from a browser (they carry an
Origin) or that name another host (DNS rebinding) are refused.
"""
import json
import os
import select
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlsplit

from PyQt6.QtCore import QObject

from config import APP_VERSION
from i18n import tr
from services import tasks
from services.activities import parse

PORT = int(os.environ.get("DYNAMIC_ISLAND_PORT", "5199"))
MAX_BODY = 4 * 1024 * 1024
PERMISSION_WAIT = 590


class PermissionRequest:
    """One question from Claude Code. The HTTP thread waits on it until somebody answers."""

    def __init__(self, payload):
        self.payload = payload
        self.answer = None
        self._event = threading.Event()

    def resolve(self, decision):
        """decision: "allow", "always", "deny" or None (answered somewhere else)."""
        self.answer = decision
        self._event.set()

    def wait(self, still_there, timeout=PERMISSION_WAIT):
        for _ in range(int(timeout * 2)):
            if self._event.wait(.5):
                return self.answer
            if not still_there():
                return None
        return None

    def suggestions(self):
        s = self.payload.get("permission_suggestions")
        return [x for x in s if isinstance(x, dict)] if isinstance(s, list) else []

    def response(self):
        if self.answer not in ("allow", "always", "deny"):
            return None
        decision = {"behavior": "deny" if self.answer == "deny" else "allow"}
        if self.answer == "deny":
            decision["message"] = "Denied from Dynamic Island"
        if self.answer == "always" and self.suggestions():
            decision["updatedPermissions"] = self.suggestions()
        return {"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": decision}}


class LocalAPI(QObject):
    def __init__(self, activities, alerts, agents, media):
        super().__init__()
        self.activities, self.alerts, self.agents, self.media = activities, alerts, agents, media
        self.server = None
        self.error = ""

    def start(self, port=PORT):
        if self.server:
            return True
        try:
            self.server = ThreadingHTTPServer(("127.0.0.1", port), self._handler())
        except OSError as e:
            self.error = tr("Port {port} is taken: {reason}", port=port, reason=e.strerror or e)
            return False
        self.server.daemon_threads = True
        self.error = ""
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return True

    def stop(self):
        if self.server:
            server, self.server = self.server, None
            threading.Thread(target=lambda: (server.shutdown(), server.server_close()), daemon=True).start()

    # On the Qt thread
    def _notify(self, a):
        self.activities.upsert(a)
        self.alerts.push(a["title"] or f"{round((a['progress'] or 0) * 100)}%", a["subtitle"], a["icon"], a["color"],
                         "activities", a["action"], min(a["duration"] or 5.0, 30.0))

    def _handler(api):
        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            server_version = "DynamicIsland"
            sys_version = ""

            def log_message(self, *args):
                pass

            def _reply(self, code, body=None):
                data = b"" if body is None else json.dumps(body).encode()
                self.send_response(code)
                if data:
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _allowed(self):
                host = (self.headers.get("Host") or "").rsplit(":", 1)[0].lower()
                if self.headers.get("Origin") or host not in ("127.0.0.1", "localhost"):
                    self.close_connection = True
                    self._reply(403, {"error": "browser requests are not accepted"})
                    return False
                return True

            def _json(self):
                try:
                    length = int(self.headers.get("Content-Length") or 0)
                    if not 0 < length <= MAX_BODY:
                        raise ValueError
                    return json.loads(self.rfile.read(length).decode("utf-8"))
                except ValueError:
                    self.close_connection = True
                    self._reply(400, {"error": "send a JSON body"})
                    return None

            def _connected(self):
                try:
                    if select.select([self.connection], [], [], 0)[0]:
                        return self.connection.recv(1, socket.MSG_PEEK) != b""
                    return True
                except OSError:
                    return False

            def do_POST(self):
                if not self._allowed():
                    return
                path = urlsplit(self.path).path.rstrip("/")
                if path not in ("/notify", "/activity", "/claude/hook"):
                    self.close_connection = True
                    return self._missing()
                body = self._json()
                if body is None:
                    return
                if path == "/claude/hook":
                    return self._hook(body)
                try:
                    a = parse(body)
                except ValueError as e:
                    return self._reply(400, {"error": str(e)})
                if path == "/notify":
                    a["duration"] = a["duration"] or 5.0
                if path == "/notify" or a["expand"]:
                    tasks.on_main(lambda: api._notify(a))
                else:
                    tasks.on_main(lambda: api.activities.upsert(a))
                self._reply(200, {"id": a["id"]})

            def _hook(self, body):
                if not isinstance(body, dict):
                    return self._reply(400, {"error": "send a JSON object"})
                if body.get("hook_event_name") != "PermissionRequest":
                    tasks.on_main(lambda: api.agents.on_hook(body))
                    return self._reply(204)
                request = PermissionRequest(body)
                tasks.on_main(lambda: api.agents.add_permission(request))
                request.wait(self._connected)
                tasks.on_main(lambda: api.agents.drop_permission(request))
                answer = request.response()
                try:
                    self._reply(200 if answer else 204, answer)
                except OSError:
                    pass

            def do_DELETE(self):
                if not self._allowed():
                    return
                path = urlsplit(self.path).path
                if not path.startswith("/activity/"):
                    return self._missing()
                key = unquote(path[len("/activity/"):])
                if key not in api.activities.items:
                    return self._reply(404, {"error": "no such activity"})
                tasks.on_main(lambda: api.activities.remove(key))
                self._reply(200, {"removed": key})

            def do_GET(self):
                if not self._allowed():
                    return
                if urlsplit(self.path).path.rstrip("/") != "/status":
                    return self._missing()
                keys = ("id", "title", "subtitle", "icon", "progress", "priority", "source")
                m = api.media.current
                self._reply(200, {
                    "name": "Dynamic Island for Windows", "version": APP_VERSION,
                    "activities": [{k: a[k] for k in keys} for a in api.activities.ordered()],
                    "media": {"title": m["title"], "artist": m["artist"], "isPlaying": m["is_playing"],
                              "source": m["source"]} if m["has_media"] else None})

            def _missing(self):
                self._reply(404, {"error": "unknown route", "routes": [
                    "POST /notify", "POST /activity", "DELETE /activity/{id}", "GET /status", "POST /claude/hook"]})

        return Handler
