from PyQt6.QtWidgets import QHBoxLayout

from i18n import tr
from modules.base import Module
from styles import theme
from ui.widgets import Card, Chart, Level, label


def rate(n):
    n = n * 8 / 1000  # Task Manager counts bits
    return f"{n:.0f} Kbps" if n < 1000 else f"{n / 1000:.1f} Mbps"


class Meter(Card):
    def __init__(self, name):
        super().__init__(margins=(14, 10, 14, 11), spacing=2)
        top = QHBoxLayout()
        self.name, self.note = label(name, "muted"), label("", "small")
        top.addWidget(self.name)
        top.addStretch()
        top.addWidget(self.note)
        self.box.addLayout(top)
        self.value = label("0%", "figure")
        self.box.addWidget(self.value)
        self.bar = Level(thickness=7)
        self.box.addWidget(self.bar)

    def set(self, pct, note, tint):
        self.value.setText(f"{pct:.0f}%")
        self.note.setText(note)
        self.bar.tint = theme()["danger"] if pct >= 92 else tint
        self.bar.set_value(pct / 100)


class SystemModule(Module):
    id, title, icon = "system", "System monitor", "system"
    TINT = "success"
    HEIGHT = 216

    def __init__(self, hub):
        super().__init__(hub)
        row = QHBoxLayout()
        row.setSpacing(10)
        self.cpu, self.mem, self.gpu, self.battery = Meter(tr("CPU")), Meter(tr("Memory")), Meter(tr("GPU")), Meter(tr("Battery"))
        for m in (self.cpu, self.mem, self.gpu, self.battery):
            row.addWidget(m, 1)
        self.box.addLayout(row)
        self.chart = Chart()
        self.box.addWidget(self.chart, 1)
        foot = QHBoxLayout()
        self.net, self.up = label("", "small"), label("", "small")
        foot.addWidget(self.net)
        foot.addStretch()
        foot.addWidget(self.up)
        self.box.addLayout(foot)
        hub.system.stats_updated.connect(self._stats)
        self._stats(hub.system.stats)

    def busy(self):
        s = self.hub.system.stats
        return bool(s) and max(s["cpu_percent"], s["mem_percent"]) >= 92

    def opened(self):
        self._stats(self.hub.system.stats)

    def _stats(self, s):
        if not s:
            self.gpu.hide()
            self.battery.hide()
            return
        if not self.isVisible() and self.chart.series:
            return
        t, h = theme(), self.hub.system.history
        self.cpu.set(s["cpu_percent"], "", t["accent"])
        self.mem.set(s["mem_percent"], tr("{used} of {total} GB", used=f"{s['mem_used_gb']:.1f}",
                                               total=f"{s['mem_total_gb']:.0f}"), t["accent2"])
        self.gpu.setVisible(s["gpu_percent"] is not None)
        if s["gpu_percent"] is not None:
            self.gpu.set(s["gpu_percent"], "", t["success"])
        self.battery.setVisible(s["battery_percent"] is not None)
        if s["battery_percent"] is not None:
            self.battery.set(s["battery_percent"], tr("Charging") if s["battery_plugged"] else "", t["success"])
            self.battery.bar.tint = t["danger"] if s["battery_percent"] <= 20 else t["success"]
        self.chart.set_series([(h["mem"], t["accent2"]), (h["gpu"], t["success"]), (h["cpu"], t["accent"])])
        self.net.setText(tr("Down {down}   Up {up}", down=rate(s["net_down"]), up=rate(s["net_up"])))
        self.up.setText(tr("On for {time}", time=s["uptime"]))
