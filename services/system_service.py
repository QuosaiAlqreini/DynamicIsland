"""CPU, memory, GPU, network and battery, with the last minute kept for the chart."""
import time
from collections import deque

import psutil
from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from config import ConfigManager
from i18n import tr
from services import tasks

try:
    import win32pdh
except ImportError:
    win32pdh = None

SUSTAINED = 30


class GpuCounter:
    """The busiest 3D engine total, the way Task Manager counts it."""

    def __init__(self):
        self.query = self.counter = None
        if win32pdh:
            try:
                self.query = win32pdh.OpenQuery()
                self.counter = win32pdh.AddEnglishCounter(
                    self.query, r"\GPU Engine(*engtype_3D)\Utilization Percentage")
                win32pdh.CollectQueryData(self.query)
            except Exception:  # pywintypes.error; machines without the counter
                self.counter = None

    def read(self):
        if not self.counter:
            return None
        try:
            win32pdh.CollectQueryData(self.query)
            values = win32pdh.GetFormattedCounterArray(self.counter, win32pdh.PDH_FMT_DOUBLE)
            return min(100.0, sum(values.values()))
        except Exception:
            return None


def busiest(kind):
    """The name of the app that uses the most CPU or memory, its processes added up."""
    procs = list(psutil.process_iter(["name", "memory_info"]))
    totals = {}
    if kind == "cpu":
        for p in procs:
            try:
                p.cpu_percent()
            except psutil.Error:
                pass
        time.sleep(1)
    for p in procs:
        try:
            v = p.cpu_percent() if kind == "cpu" else p.info["memory_info"].rss
        except (psutil.Error, AttributeError):
            continue
        name = (p.info["name"] or "").removesuffix(".exe")
        if name and name != "System Idle Process":
            totals[name] = totals.get(name, 0) + v
    return max(totals, key=totals.get) if totals else ""


class SystemMonitorService(QObject):
    stats_updated = pyqtSignal(dict)

    def __init__(self, alerts, interval_ms=1000):
        super().__init__()
        self.alerts, self.config = alerts, ConfigManager()
        self.interval_ms = interval_ms
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._collect)
        self.history = {k: deque(maxlen=60) for k in ("cpu", "mem", "gpu")}
        self.stats = {}
        self.gpu = GpuCounter()
        self._net = None
        self._over = {"cpu": 0, "mem": 0}
        self._battery = None

    def start(self):
        psutil.cpu_percent(interval=None)
        self._collect()
        self.timer.start(self.interval_ms)

    def _collect(self):
        mem, battery, net, now = psutil.virtual_memory(), None, psutil.net_io_counters(), time.time()
        if hasattr(psutil, "sensors_battery"):
            battery = psutil.sensors_battery()
        down = up = 0.0
        if self._net and net:
            t, sent, recv = self._net
            dt = max(.1, now - t)
            down, up = max(0, net.bytes_recv - recv) / dt, max(0, net.bytes_sent - sent) / dt
        if net:
            self._net = (now, net.bytes_sent, net.bytes_recv)
        up_s = int(now - psutil.boot_time())
        self.publish({
            "cpu_percent": psutil.cpu_percent(interval=None), "mem_percent": mem.percent,
            "mem_used_gb": mem.used / 1024 ** 3, "mem_total_gb": mem.total / 1024 ** 3,
            "gpu_percent": self.gpu.read(), "net_down": down, "net_up": up,
            "battery_percent": int(battery.percent) if battery else None,
            "battery_plugged": bool(battery.power_plugged) if battery else True,
            "uptime": f"{up_s // 86400}d {up_s % 86400 // 3600}h" if up_s >= 86400 else
                      f"{up_s // 3600}h {up_s % 3600 // 60}m"})

    def publish(self, s):
        self.stats = s
        self.history["cpu"].append(s["cpu_percent"] / 100)
        self.history["mem"].append(s["mem_percent"] / 100)
        if s["gpu_percent"] is not None:
            self.history["gpu"].append(s["gpu_percent"] / 100)
        self._watch_battery(s)
        self._watch_load("cpu", s["cpu_percent"], tr("CPU"))
        self._watch_load("mem", s["mem_percent"], tr("Memory"))
        self.stats_updated.emit(s)

    def _watch_battery(self, s):
        pct, plugged = s["battery_percent"], s["battery_plugged"]
        if pct is None:
            return
        old, self._battery = self._battery, (pct, plugged)
        if old is None:
            return
        if plugged != old[1]:
            self.alerts.push(tr("Charging") if plugged else tr("On battery"), f"{pct}%", "charging" if plugged else "battery",
                             "success" if plugged else None, "system", duration=3, keep=False)
        for limit in (20, 10):
            if not plugged and pct <= limit < old[0]:
                self.alerts.push(tr("Battery is low"), tr("{n}% left", n=pct), "battery", "danger", "system")
                break

    def _watch_load(self, key, value, name):
        if value < 92:
            self._over[key] = 0
            return
        self._over[key] += 1
        if self._over[key] == SUSTAINED and self.config.get("system_alerts"):
            tasks.run(lambda: busiest(key), lambda app: self.alerts.push(
                
                tr("{name} has been full for {n} seconds", name=name, n=SUSTAINED),
                tr("{name} is using the most", name=app) if app else "", "warning",
                "warning", "system"))
