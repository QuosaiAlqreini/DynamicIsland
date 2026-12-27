"""The master volume and the live output level, through Windows Core Audio."""
from PyQt6.QtCore import QObject, QTimer, pyqtSignal

try:
    from comtypes import CLSCTX_ALL, COMError
    from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume, IAudioMeterInformation
    HAS_AUDIO = True
except (ImportError, OSError):
    HAS_AUDIO = False
    COMError = OSError


class AudioService(QObject):
    volume_changed = pyqtSignal(float, bool, bool)  # level, muted, changed outside the island

    def __init__(self):
        super().__init__()
        self.level, self.muted, self.available = 0.0, False, False
        self._endpoint = self._meter = None
        self._own = False
        self.poll = QTimer(self)
        self.poll.timeout.connect(self._poll)
        self.reopen = QTimer(self)
        self.reopen.timeout.connect(self._open)

    def start(self):
        if HAS_AUDIO:
            self._open()
            self.poll.start(200)
            self.reopen.start(5000)  # follows a change of the default output

    def _open(self):
        try:
            device = AudioUtilities.GetSpeakers()
            device = getattr(device, "_dev", device)  # older pycaw returns the raw device
            self._endpoint = device.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None).QueryInterface(
                IAudioEndpointVolume)
            self._meter = device.Activate(IAudioMeterInformation._iid_, CLSCTX_ALL, None).QueryInterface(
                IAudioMeterInformation)
            first, self.available = not self.available, True
            if first:
                self.level = self._endpoint.GetMasterVolumeLevelScalar()
                self.muted = bool(self._endpoint.GetMute())
                self.volume_changed.emit(self.level, self.muted, False)
        except (COMError, OSError, AttributeError):
            self._endpoint = self._meter = None
            self.available = False

    def _poll(self):
        if not self._endpoint:
            return
        try:
            level, muted = self._endpoint.GetMasterVolumeLevelScalar(), bool(self._endpoint.GetMute())
        except (COMError, OSError):
            self._endpoint = None
            return
        if abs(level - self.level) > .004 or muted != self.muted:
            self.level, self.muted = level, muted
            self.volume_changed.emit(level, muted, not self._own)
        self._own = False

    def set_level(self, value):
        value = max(0.0, min(1.0, value))
        if self._endpoint:
            self._own = True
            self._endpoint.SetMasterVolumeLevelScalar(value, None)
            if self.muted and value > 0:
                self._endpoint.SetMute(0, None)
            self.level, self.muted = value, False if value > 0 else self.muted
            self.volume_changed.emit(self.level, self.muted, False)

    def toggle_mute(self):
        if self._endpoint:
            self._own = True
            self.muted = not self.muted
            self._endpoint.SetMute(int(self.muted), None)
            self.volume_changed.emit(self.level, self.muted, False)

    def peak(self):
        """The loudness right now from 0 to 1, or None when Windows cannot tell."""
        try:
            return float(self._meter.GetPeakValue()) if self._meter else None
        except (COMError, OSError):
            return None
