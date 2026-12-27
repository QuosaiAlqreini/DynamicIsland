"""What is playing, from Windows' own media controls (Spotify, browsers, Apple Music, VLC...)."""
import asyncio
import importlib.util
import threading
import time

from PyQt6.QtCore import QObject, pyqtSignal

from i18n import tr
from services import tasks, windows_shell

# winsdk makes the thread that first imports it a multithreaded COM thread. On the Qt thread that would break
# drag and drop, the clipboard and the volume control, so only the media thread imports it.
HAS_WINSDK = importlib.util.find_spec("winsdk") is not None

EMPTY = {"title": "", "artist": "", "album": "", "is_playing": False, "has_media": False, "source": "",
         "position_sec": 0.0, "duration_sec": 0.0, "at": 0.0, "art": None}
APP_NAMES = ("Spotify", "Chrome", "Edge", "Firefox", "Brave", "Opera", "AppleMusic", "VLC", "Zune")
PRETTY = {"AppleMusic": "Apple Music", "Zune": "Media Player"}


def app_name(app_id):
    for n in APP_NAMES:
        if n.lower() in (app_id or "").lower():
            return PRETTY.get(n, n)
    tail = (app_id or "Player").split("!")[-1].rsplit("\\", 1)[-1]
    return tail[:-4] if tail.lower().endswith(".exe") else tail


class MediaService(QObject):
    media_updated = pyqtSignal(dict)

    def __init__(self, interval_ms=1000):
        super().__init__()
        self.interval = interval_ms / 1000
        self.current = dict(EMPTY)
        self.loop = None
        self._manager = None
        self._art = (None, None)

    def start(self):
        if HAS_WINSDK and self.loop is None:
            self.loop = asyncio.new_event_loop()
            threading.Thread(target=self._thread, daemon=True).start()
        self.media_updated.emit(self.current)

    def _thread(self):
        global wmc, streams
        import winsdk.windows.media.control as wmc
        import winsdk.windows.storage.streams as streams
        asyncio.set_event_loop(self.loop)
        self.loop.run_until_complete(self._watch())

    async def _watch(self):
        while True:
            await self._refresh()
            await asyncio.sleep(self.interval)

    async def _refresh(self):
        try:
            data = await self._read()
        except Exception as e:  # players come and go in the middle of a call
            print(f"Media read failed: {e}")
            return
        tasks.on_main(lambda: self.publish(data))

    def publish(self, data):
        self.current = data
        self.media_updated.emit(data)

    async def _session(self):
        if self._manager is None:
            self._manager = await wmc.GlobalSystemMediaTransportControlsSessionManager.request_async()
        return self._manager.get_current_session()

    async def _read(self):
        session = await self._session()
        if not session:
            return dict(EMPTY)
        info = await session.try_get_media_properties_async()
        playback, line = session.get_playback_info(), session.get_timeline_properties()
        playing = bool(playback) and playback.playback_status == \
            wmc.GlobalSystemMediaTransportControlsSessionPlaybackStatus.PLAYING
        pos = dur = 0.0
        now = time.time()
        if line:
            pos, dur = line.position.total_seconds(), line.end_time.total_seconds()
            # Players report a position every few seconds. Move it up to now.
            age = now - line.last_updated_time.timestamp() if line.last_updated_time.year > 2000 else 0
            if playing and 0 < age < 3600:
                pos = min(pos + age, dur) if dur else pos
        title, artist = info.title or tr("Unknown track"), info.artist or info.album_artist or ""
        key = (title, artist, info.album_title)
        if self._art[0] != key:
            art = await self._thumbnail(info.thumbnail)
            if art:  # some players send the picture a moment after the title
                self._art = (key, art)
        return {"title": title, "artist": artist, "album": info.album_title or "", "is_playing": playing,
                "has_media": True, "source": app_name(session.source_app_user_model_id), "position_sec": pos,
                "duration_sec": dur, "at": now, "art": self._art[1] if self._art[0] == key else None}

    async def _thumbnail(self, ref):
        if not ref:
            return None
        try:
            stream = await ref.open_read_async()
            size = min(int(stream.size), 8_000_000)
            buf = await stream.read_async(streams.Buffer(size), size, streams.InputStreamOptions.READ_AHEAD)
            data = bytearray(buf.length)
            streams.DataReader.from_buffer(buf).read_bytes(data)
            return bytes(data)
        except (OSError, ValueError):
            return None

    def position(self):
        m = self.current
        pos = m["position_sec"] + (time.time() - m["at"] if m["is_playing"] and m["at"] else 0)
        return min(pos, m["duration_sec"]) if m["duration_sec"] else pos

    def _command(self, key, call):
        """Ask the current player. Without one, press the media key, which can wake the last player."""
        async def go():
            try:
                session = await self._session()
                if session:
                    await call(session)
                    await asyncio.sleep(.15)
                    await self._refresh()
                    return
            except OSError as e:
                print(f"Media command failed: {e}")
            if key:
                windows_shell.media_key(key)

        if self.loop:
            asyncio.run_coroutine_threadsafe(go(), self.loop)
        elif key:
            windows_shell.media_key(key)

    def toggle_play_pause(self):
        self._command("toggle", lambda s: s.try_toggle_play_pause_async())

    def next_track(self):
        self._command("next", lambda s: s.try_skip_next_async())

    def previous_track(self):
        self._command("prev", lambda s: s.try_skip_previous_async())

    def seek(self, fraction):
        dur = self.current["duration_sec"]
        if dur:
            ticks = int(dur * fraction * 10_000_000)
            self.current = {**self.current, "position_sec": dur * fraction, "at": time.time()}
            self._command(None, lambda s: s.try_change_playback_position_async(ticks))
