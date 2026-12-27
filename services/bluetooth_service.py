"""Connected Bluetooth devices and their batteries.

Windows' own Bluetooth API says what is connected. The battery is a property that Windows keeps on one of the
device's nodes, the same number that its Settings app shows. Not every device reports one.
"""
import asyncio
import ctypes
import importlib.util
import re
import sys
import threading

from PyQt6.QtCore import QObject, pyqtSignal

from config import ConfigManager
from i18n import tr
from services import tasks

AVAILABLE = sys.platform == "win32" and importlib.util.find_spec("winsdk") is not None
INTERVAL = 3
ENUMERATORS = ("BTHENUM", "BTHLE", "BTHLEDEVICE", "BTHHFENUM")
BATTERY_KEY = ("104EA319-6EE2-4701-BD47-8DDBF425BBE5", 2)
_ADDRESS = re.compile(r"([0-9a-f]{2}(?::[0-9a-f]{2}){5})$", re.I)
_NAMES = (
    ("keyboard", r"keyboard|keychron|\bkeys\b|\bk\d{3}\b"),
    ("mouse", r"mouse|\bmx (master|anywhere)|trackpad|trackball"),
    ("gamepad", r"controller|gamepad|dualsense|dualshock|joy-?con|xbox"),
    ("headphones", r"buds|pods|head(phone|set)|ear|\bw[hf]-|bose|beats|jabra|soundcore|jbl (tune|live)"),
    ("speaker", r"speaker|soundbar|boom|jbl|sonos|echo"),
    ("watch", r"watch|\bband\b"),
    ("phone", r"phone|galaxy [as]\d|pixel \d"),
)


def address_of(device_id):
    """The address at the end of a WinRT device id, as it appears in the ids of device nodes."""
    m = _ADDRESS.search(device_id or "")
    return m.group(1).replace(":", "").upper() if m else ""


def kind_of(name, major=None, minor=None):
    """The icon for a device. major and minor: its Bluetooth class of device, when it has one."""
    if major == 2:
        return "phone"
    if major == 5 and minor:
        if minor & 0x10:
            return "keyboard"
        if minor & 0x20:
            return "mouse"
        if minor & 0x0F in (1, 2):
            return "gamepad"
    if major == 4 and minor in (1, 2, 6):
        return "headphones"
    if major == 4 and minor in (5, 7, 10):
        return "speaker"
    for kind, pattern in _NAMES:
        if re.search(pattern, name, re.I):
            return kind
    return "headphones" if major == 4 else "bluetooth"


class Nodes:
    """Reads batteries from the device tree with the Configuration Manager API."""
    PRESENT, ENUMERATOR, BYTE = 0x100, 0x1, 0x3

    def __init__(self):
        import uuid
        from ctypes import wintypes as w

        class Key(ctypes.Structure):
            _fields_ = [("guid", ctypes.c_ubyte * 16), ("pid", w.ULONG)]
        self.api = ctypes.WinDLL("cfgmgr32")
        self.api.CM_Get_Device_ID_List_SizeW.argtypes = [ctypes.POINTER(w.ULONG), w.LPCWSTR, w.ULONG]
        self.api.CM_Get_Device_ID_ListW.argtypes = [w.LPCWSTR, ctypes.c_void_p, w.ULONG, w.ULONG]
        self.api.CM_Locate_DevNodeW.argtypes = [ctypes.POINTER(w.DWORD), w.LPCWSTR, w.ULONG]
        self.api.CM_Get_DevNode_PropertyW.argtypes = [
            w.DWORD, ctypes.POINTER(Key), ctypes.POINTER(w.ULONG), ctypes.c_void_p, ctypes.POINTER(w.ULONG), w.ULONG]
        self.ULONG = w.ULONG
        self.key = Key((ctypes.c_ubyte * 16)(*uuid.UUID(BATTERY_KEY[0]).bytes_le), BATTERY_KEY[1])

    def ids(self, enumerator):
        size, flags = self.ULONG(), self.PRESENT | self.ENUMERATOR
        if self.api.CM_Get_Device_ID_List_SizeW(ctypes.byref(size), enumerator, flags) or size.value < 2:
            return []
        buf = ctypes.create_unicode_buffer(size.value)
        if self.api.CM_Get_Device_ID_ListW(enumerator, buf, size.value, flags):
            return []
        return [x for x in buf[:].split("\0") if x]

    def battery(self, node_id):
        node, kind, value, size = self.ULONG(), self.ULONG(), ctypes.c_ubyte(), self.ULONG(1)
        if self.api.CM_Locate_DevNodeW(ctypes.byref(node), node_id, 0) or self.api.CM_Get_DevNode_PropertyW(
                node, ctypes.byref(self.key), ctypes.byref(kind), ctypes.byref(value), ctypes.byref(size), 0):
            return None
        return value.value if kind.value == self.BYTE and value.value <= 100 else None

    def batteries(self, addresses):
        out = {}
        for enumerator in ENUMERATORS:
            for node_id in self.ids(enumerator):
                address = next((a for a in addresses if a in node_id.upper()), None)
                if address and address not in out:
                    level = self.battery(node_id)
                    if level is not None:
                        out[address] = level
        return out


class BluetoothService(QObject):
    changed = pyqtSignal()

    def __init__(self, alerts):
        super().__init__()
        self.alerts, self.config = alerts, ConfigManager()
        self.available = AVAILABLE
        self.devices = []   # {"id", "name", "kind", "battery"}; battery is None when the device reports none
        self._seen = None   # what the last scan found
        self._warned = {}
        self._kinds = {}
        self._wake = threading.Event()

    def start(self):
        if self.available:
            threading.Thread(target=self._loop, daemon=True).start()

    def refresh(self):
        self._wake.set()

    # On its own thread. winsdk is imported here for the reason given in media_service.
    def _loop(self):
        try:
            from winsdk import _winrt
            _winrt.init_apartment(_winrt.MTA)
        except (ImportError, OSError):
            pass  # the thread already has an apartment
        failed = False
        while True:
            try:
                found = asyncio.run(self._scan())
                tasks.on_main(lambda f=found: self.publish(f))
                failed = False
            except Exception as e:  # no Bluetooth, or the radio is being switched
                if not failed:
                    print(f"Bluetooth: {e}")
                failed = True
                tasks.on_main(lambda: self.publish([]))
            self._wake.wait(INTERVAL)
            self._wake.clear()

    async def _scan(self):
        import winsdk.windows.devices.bluetooth as bt
        import winsdk.windows.devices.enumeration as enumeration
        found = {}
        for cls in (bt.BluetoothDevice, bt.BluetoothLEDevice):
            query = cls.get_device_selector_from_connection_status(bt.BluetoothConnectionStatus.CONNECTED)
            for info in await enumeration.DeviceInformation.find_all_async(query, []):
                address = address_of(info.id)
                if not address or address in found:
                    continue
                if address not in self._kinds:
                    self._kinds[address] = await self._kind(cls, info) if cls is bt.BluetoothDevice else kind_of(info.name)
                found[address] = {"id": address, "name": info.name or tr("Bluetooth device"),
                                  "kind": self._kinds[address], "battery": None}
        if found:
            for address, level in Nodes().batteries(list(found)).items():
                found[address]["battery"] = level
        return list(found.values())

    async def _kind(self, cls, info):
        major = minor = None
        try:
            c = (await cls.from_id_async(info.id)).class_of_device
            major, minor = int(c.major_class), int(c.minor_class)
        except (OSError, AttributeError):
            pass
        return kind_of(info.name, major, minor)

    # On the Qt thread
    def publish(self, found):
        """Take over a scan. A device has to be there, or gone, twice in a row before it counts: links flicker."""
        new, old = {d["id"]: d for d in found}, {d["id"]: d for d in self.devices}
        first, seen = self._seen is None, self._seen or set()
        self._seen = set(new)
        now = {k: d for k, d in new.items() if first or k in old or k in seen}
        now |= {k: d for k, d in old.items() if k not in new and k in seen}
        joined, left = [now[k] for k in now if k not in old], [old[k] for k in old if k not in now]
        before, self.devices = self.devices, sorted(now.values(), key=lambda d: d["name"].lower())
        if self.config.get("bluetooth_alerts") and not first:
            for d in left:
                self.alerts.push(d["name"], tr("Disconnected"), d["kind"], None, "devices", duration=3, keep=False)
            for d in joined:
                if d["battery"] is None or d["battery"] > 20:  # a low battery gets its own alert below
                    text = tr("Connected") if d["battery"] is None else tr("Connected, battery {n}%", n=d["battery"])
                    self.alerts.push(d["name"], text, d["kind"], "accent", "devices", duration=4, keep=False)
        for d in self.devices:
            self._watch(d)
        if self.devices != before or first:
            self.changed.emit()

    def _watch(self, d):
        level = d["battery"]
        if level is None:
            return
        if level > 25:
            self._warned.pop(d["id"], None)
            return
        for limit in (10, 20):
            if level <= limit:
                if self._warned.get(d["id"], 100) > limit:
                    self._warned[d["id"]] = limit
                    if self.config.get("bluetooth_battery_alerts"):
                        self.alerts.push(tr("{name} is low", name=d["name"]), tr("{n}% left", n=level), d["kind"], "danger",
                                         "devices")
                return

    def lowest(self):
        """The device that needs charging first, or None."""
        return min((d for d in self.devices if d["battery"] is not None), key=lambda d: d["battery"], default=None)
