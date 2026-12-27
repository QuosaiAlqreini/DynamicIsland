"""The island itself.

The window is a fixed, transparent canvas. The island is painted inside it and moved by springs, so nothing
has to resize a real window 100 times a second. A cursor check decides when the canvas takes clicks: outside the
island's outline they go to the app behind it.
"""
import time

from PyQt6.QtCore import QElapsedTimer, QPoint, QPointF, QRect, QRectF, Qt, QTimer
from PyQt6.QtGui import QCursor, QGuiApplication, QPixmap, QRegion
from PyQt6.QtWidgets import QApplication, QLineEdit, QMenu, QWidget

from i18n import tr
from modules import MODULES
from services import windows_shell
from styles import THEMES, stylesheet, theme, use_theme
from ui import compact, icons, surface
from ui.nav import Launcher, NavBar
from ui.widgets import painter

CANVAS_W, CANVAS_H = 720, 580
WIDTH, SIDE, NAV_TOP, NAV_H, GAP, BOTTOM = 610, 20, 9, 36, 12, 20
RADIUS = 30.0
BUBBLE, BUBBLE_GAP = 40, 8
FLOAT, LOWEST = 8, 100  # usual distance from the edge of the screen, and how far the mouse can drag it


class Spring:
    def __init__(self, value, stiffness=330.0, damping=27.0):
        self.value = self.target = float(value)
        self.velocity, self.k, self.c = 0.0, stiffness, damping

    def step(self, dt):
        self.velocity += (-self.k * (self.value - self.target) - self.c * self.velocity) * dt
        self.value += self.velocity * dt

    def resting(self, eps):
        return abs(self.value - self.target) < eps and abs(self.velocity) < eps * 12

    def snap(self):
        self.value, self.velocity = self.target, 0.0


class DynamicIslandWindow(QWidget):
    def __init__(self, hub):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool)
        self.hub, self.config = hub, hub.config
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAcceptDrops(True)
        self.setWindowTitle("Dynamic Island")
        self.setFixedSize(CANVAS_W, CANVAS_H)
        use_theme(self.config.get("theme"))
        self.setStyleSheet(stylesheet())

        self.is_expanded = self.pinned = self.tucked = self.fullscreen = False
        self.current = None  # a module id, or None for the launcher
        self.alert = self.volume = None
        self.volume_until = 0.0
        self.snapshot, self._after = None, []
        self.drag = self.drag_offset = None
        self.last_open = 0.0
        self.line = compact.content(hub)
        self.fade = 1.0
        self.phase, self.angle = 0.0, 0.0
        self._through = None

        # The clipped view: the page keeps its final size while the island grows around it.
        self.view = QWidget(self)
        self.view.hide()
        self.page = QWidget(self.view)
        self.nav = NavBar(self.config.get("page_dots"))
        self.nav.setParent(self.page)
        self._connect_nav()
        self.launcher = Launcher()
        self.launcher.setParent(self.page)
        self.launcher.picked.connect(self._launch)
        self.modules = {}
        for key, cls in MODULES.items():
            m = cls(hub)
            m.setParent(self.page)
            m.hide()
            m.height_changed.connect(lambda k=key: self._module_height(k))
            m.state_changed.connect(self._module_state)
            self.modules[key] = m

        w, h = compact.size(self.line)
        self.w, self.h, self.open = Spring(w), Spring(h), Spring(0, 380, 38)
        self.clock = QElapsedTimer()
        self.anim = QTimer(self, interval=8, timerType=Qt.TimerType.PreciseTimer)
        self.anim.timeout.connect(self._step)
        self.poll = QTimer(self, interval=50)
        self.poll.timeout.connect(self._poll)
        self.poll.start()
        self.slow = QTimer(self, interval=1000)
        self.slow.timeout.connect(self._second)
        self.slow.start()
        self.motion = QTimer(self, interval=40)
        self.motion.timeout.connect(self._motion)
        self.hover_timer = QTimer(self, singleShot=True)
        self.hover_timer.timeout.connect(self.expand)
        self.leave_timer = QTimer(self, singleShot=True)
        self.leave_timer.timeout.connect(self._leave)
        self.alert_timer = QTimer(self, singleShot=True)
        self.alert_timer.timeout.connect(self._alert_over)

        for signal in (hub.media.media_updated, hub.activities.changed, hub.agents.changed, hub.alerts.changed,
                       hub.weather.changed, hub.system.stats_updated):
            signal.connect(self.refresh)
        hub.alerts.show.connect(self.show_alert)
        hub.audio.volume_changed.connect(self._volume)
        hub.open_requested.connect(self.open_module)
        hub.ask_requested.connect(self.ask_about)
        hub.shelve_requested.connect(self.shelve)
        hub.look_changed.connect(self.apply_look)
        hub.modules_changed.connect(self._modules_changed)
        app = QGuiApplication.instance()
        for signal in (app.screenAdded, app.screenRemoved, app.primaryScreenChanged):
            signal.connect(lambda *_: QTimer.singleShot(300, self.place))
        self.current = self._first_module()
        self.place()
        self.refresh()

    # ------------------------------------------------------------ place and shape

    def _connect_nav(self):
        self.nav.picked.connect(self.switch)
        self.nav.launcher.connect(lambda: self.switch(None if self.current else self._first_module()))
        self.nav.settings.connect(lambda: self.hub.settings_requested.emit(""))
        self.nav.pin.connect(self._set_pinned)

    @property
    def notch(self):
        return bool(self.config.get("notch_mode")) and self.config.get("position") == "top"

    @property
    def at_bottom(self):
        return self.config.get("position") == "bottom"

    @property
    def offset(self):
        """Distance between the island and its edge of the screen."""
        if self.drag_offset is not None:
            return self.drag_offset
        return 0 if self.notch else max(0, int(self.config.get("anchor_top_offset")))

    def target_screen(self):
        name = self.config.get("monitor")
        return next((s for s in QGuiApplication.screens() if s.name() == name), QGuiApplication.primaryScreen())

    def place(self):
        screen = self.target_screen()
        if not screen:
            return
        g = screen.geometry()
        room = max(0, (g.width() - WIDTH) // 2 - 12)
        x = g.center().x() - CANVAS_W // 2 + max(-room, min(room, int(self.config.get("x_offset"))))
        self.move(x, self._window_y(screen))
        self.update()

    def _window_y(self, screen):
        """The canvas moves for any distance beyond the usual one, so a tall panel still fits in it."""
        extra = max(0, self.offset - FLOAT)
        if self.at_bottom:
            return screen.availableGeometry().bottom() + 1 - CANVAS_H - extra
        return screen.geometry().top() + extra

    def island_rect(self):
        w, h = max(0.0, self.w.value), max(0.0, self.h.value)
        margin = min(FLOAT, self.offset)
        y = CANVAS_H - margin - h if self.at_bottom else margin
        return QRectF((CANVAS_W - w) / 2, y, w, h)

    def _path(self, rect):
        k = max(0.0, min(1.0, self.open.value))
        r = min(rect.height() / 2, 22 + (RADIUS - 22) * k)
        return surface.outline(rect, r, self.notch), r

    def bubble_rects(self):
        if self.is_expanded or self.open.value > .4 or self.line.get("alert") or self.line.get("line") or self.tucked:
            return {}
        r = self.island_rect()
        y = r.top() + (3 if self.notch else 0)
        out = {}
        for side, b in compact.bubbles(self.hub).items():
            x = r.left() - BUBBLE_GAP - BUBBLE if side == "left" else r.right() + BUBBLE_GAP
            if self.notch:
                x += -8 if side == "left" else 8
            out[side] = (QRectF(x, y, BUBBLE, BUBBLE), b)
        return out

    # ------------------------------------------------------------ painting

    def paintEvent(self, e):
        p = painter(self)
        r = self.island_rect()
        if r.width() < 2 or r.height() < 2:
            return
        k = max(0.0, min(1.0, self.open.value))
        alpha = 1 - max(0, min(60, int(self.config.get("translucency")))) / 100
        for br, b in self.bubble_rects().values():
            path = surface.outline(br, BUBBLE / 2)
            surface.paint_shadow(p, br, BUBBLE / 2, .35, path if alpha < 1 else None)
            surface.paint_body(p, path, br, opacity=alpha)
            surface.paint_rim(p, path, br)
            compact.paint_bubble(p, br, b["kind"], self.hub)
        path, radius = self._path(r)
        surface.paint_shadow(p, r, radius, .4 + .6 * k, path if alpha < 1 else None)
        module = self.modules.get(self.current)
        tint = module.tint() if module and k > .01 else None
        if k <= .5 and self.line.get("tint") and self.line["key"] != "volume":
            tint = self.line["tint"]
        surface.paint_body(p, path, r, tint, 1.0 if self.is_expanded else .75, alpha)
        surface.paint_rim(p, path, r, self.config.get("rim"), self.config.get("rim_glow"), self.angle)
        p.save()
        p.setClipPath(path)
        if k < .98:
            p.setOpacity(max(0.0, 1 - k * 2.4) * self.fade)
            w, h = compact.size(self.line)
            compact.paint(p, QRectF(r.center().x() - w / 2, r.top() + (r.height() - h) / 2 if k < .02 else r.top(), w, h),
                          self.line, self.phase, self._loudness())
        if self.snapshot is not None:
            p.setOpacity(max(0.0, min(1.0, k * 1.6 - .5)))
            s = .94 + .06 * k
            w, h = self.snapshot.width() / self.snapshot.devicePixelRatio(), \
                self.snapshot.height() / self.snapshot.devicePixelRatio()
            p.drawPixmap(QRectF(r.center().x() - w * s / 2, r.top(), w * s, h * s), self.snapshot,
                         QRectF(self.snapshot.rect()))
        p.restore()

    def _loudness(self):
        peak = self.hub.audio.peak()
        return .7 if peak is None else min(1.0, .15 + peak * 1.4)

    def _grab_page(self):
        self.page.ensurePolished()
        dpr = self.devicePixelRatioF()
        pm = QPixmap(self.page.size() * dpr)
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.GlobalColor.transparent)
        self.page.render(pm, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
        return pm

    # ------------------------------------------------------------ motion

    def _aim(self):
        if self.tucked:
            w, h = 0.0, 0.0
        elif self.is_expanded:
            w, h = WIDTH, self._layout_page()
        else:
            w, h = compact.size(self.line)
        self.w.target, self.h.target, self.open.target = w, h, 1.0 if self.is_expanded else 0.0
        if not all(s.resting(e) for s, e in ((self.w, .3), (self.h, .3), (self.open, .003))):
            self._animate()
        else:
            self._place_view()
            self.update()

    def _animate(self):
        if not self.anim.isActive():
            self.clock.start()
            self.anim.start()

    def _step(self):
        left = min(.05, self.clock.restart() / 1000)
        while left > 0:
            dt = min(.004, left)
            for s in (self.w, self.h, self.open):
                s.step(dt)
            left -= dt
        self.fade = min(1.0, self.fade + .07)
        if all(s.resting(e) for s, e in ((self.w, .3), (self.h, .3), (self.open, .003))) and self.fade >= 1:
            for s in (self.w, self.h, self.open):
                s.snap()
            self.anim.stop()
        if self.is_expanded and self.snapshot is not None and self.open.value > .96:
            self._reveal()
        if not self.is_expanded and self.open.value < .02:
            self.snapshot = None
        self._place_view()
        self.update()
        if self.tucked and not self.anim.isActive():
            self.hide()

    def finish(self):
        """Jump to the end of the running animation."""
        for s in (self.w, self.h, self.open):
            s.snap()
        self.fade = 1.0
        self.anim.stop()
        if self.is_expanded:
            self._reveal()
        else:
            self.snapshot = None
        self._place_view()
        self.update()

    def _reveal(self):
        self.snapshot = None
        self.view.show()
        self._place_view()
        after, self._after = self._after, []
        for fn in after:
            fn()

    def _place_view(self):
        if self.is_expanded:
            r = self.island_rect()
            self.view.setGeometry(QRect(round(r.center().x() - WIDTH / 2), round(r.top()), WIDTH, max(1, round(r.height()))))

    def _layout_page(self):
        """Give the open module its size. Returns the height of the whole island."""
        m = self.modules.get(self.current)
        content = m or self.launcher
        inner = min(content.content_height(), CANVAS_H - 60 - NAV_TOP - NAV_H - GAP - BOTTOM)
        self.nav.setGeometry(SIDE - 6, NAV_TOP, WIDTH - 2 * SIDE + 12, NAV_H)
        content.setGeometry(SIDE, NAV_TOP + NAV_H + GAP, WIDTH - 2 * SIDE, inner)
        height = NAV_TOP + NAV_H + GAP + inner + BOTTOM
        self.page.setGeometry(0, 0, WIDTH, height)
        return height

    def _motion(self):
        """Keeps the bars and a moving rim going. Runs only while there is something to move."""
        moving_rim = self.config.get("rim_animated") and self.config.get("rim") != "hairline"
        bars = self.line.get("bars") and not self.is_expanded
        if not self.isVisible() or not (moving_rim or bars):
            return self.motion.stop()
        self.phase += .28
        self.angle = (self.angle + 1.2) % 360
        self.update()

    # ------------------------------------------------------------ what it shows

    def refresh(self, *_):
        line = compact.content(self.hub, self.alert, self.volume)
        if line["key"] != self.line["key"] and not self.is_expanded:
            self.fade = 0.0
            self._animate()
        self.line = line
        if not self.is_expanded:
            self._aim()
            if not self.motion.isActive():
                self.motion.start()
        self.update()

    def _second(self):
        if self.volume and time.time() > self.volume_until:
            self.volume = None
        if self.config.get("hide_in_fullscreen") and not self.tucked:
            covered = windows_shell.fullscreen_on_monitor_of(self.winId())
            if covered != self.fullscreen:
                self.fullscreen = covered
                self.setVisible(not covered)
        elif self.fullscreen:
            self.fullscreen = False
            self.setVisible(not self.tucked)
        if not self.is_expanded:
            self.refresh()

    def show_alert(self, alert):
        if self.is_expanded:
            return
        self.alert = alert
        self.refresh()
        self.alert_timer.start(int((alert["duration"] or 5) * 1000))

    def _alert_over(self):
        self.alert = None
        self.refresh()

    def _volume(self, level, muted, external):
        if external and not self.is_expanded:
            self.volume, self.volume_until = (level, muted), time.time() + 1.4
            self.refresh()

    # ------------------------------------------------------------ modules

    def enabled(self):
        off = self.config.get("disabled_modules")
        return [self.modules[k] for k in self.config.get("module_order") if k in self.modules and k not in off]

    def tabs(self):
        """Pinned modules, then busy ones and the open one, as many as fit."""
        mods, pinned = self.enabled(), self.config.get("pinned_modules")
        out = [m for m in mods if m.id in pinned or m.busy() or m.id == self.current]
        while len(out) > 9:
            extra = next((m for m in reversed(out) if m.id != self.current), None)
            out.remove(extra)
        return out

    def _first_module(self):
        ids = [m.id for m in self.enabled()]
        last = self.config.get("last_module")
        return last if last in ids else ids[0] if ids else None

    def switch(self, key):
        """Show a module, or the launcher when key is None."""
        old, new = self.modules.get(self.current), self.modules.get(key)
        if old and self.is_expanded:
            old.closed()
        self.current = key if new else None
        for m in self.modules.values():
            m.setVisible(m is new)
        self.launcher.setVisible(new is None)
        if new:
            self.config.set("last_module", key)
            if self.is_expanded:
                new.opened()
        else:
            self.launcher.set_modules(self.enabled())
        self.nav.show_tabs(self.tabs(), self.current)
        self._aim()

    def _launch(self, key):
        if key == "find":
            self.collapse()
            self.hub.find_requested.emit()
        else:
            self.switch(key)

    def _module_height(self, key):
        if self.is_expanded and key == self.current:
            self._aim()

    def _module_state(self):
        if self.is_expanded:
            self.nav.show_tabs(self.tabs(), self.current)
        self.update()

    def _modules_changed(self):
        if self.current not in [m.id for m in self.enabled()]:
            self.switch(self._first_module())
        self.nav.show_tabs(self.tabs(), self.current)
        self.refresh()

    def open_module(self, key, then=None):
        if key not in [m.id for m in self.enabled()]:
            return
        self.untuck()
        if then:
            self._after.append(then)
        if self.is_expanded:
            self.switch(key)
            if self.snapshot is None:
                self._reveal()
        else:
            self.expand(key)

    def ask_about(self, name, text, pixmap):
        ask = self.modules["ask"]
        self.open_module("ask", lambda: (self.activateWindow(), ask.attach(name, text, pixmap)))

    def open_ask(self):
        self.open_module("ask", lambda: (self.activateWindow(), self.modules["ask"].focus()))

    def shelve(self, paths):
        self.modules["shelf"].add(paths)
        self.open_module("shelf")

    # ------------------------------------------------------------ open and close

    def expand(self, key=None):
        if self.is_expanded or self.tucked:
            return
        if not key and self.line.get("module") and (self.alert or self.line["key"] == "waiting"):
            key = self.line["module"]  # hovering an alert opens what it is about
        elif not key and time.time() - self.last_open > 300 and self.line.get("module"):
            key = self.line["module"]
        if self.alert and str(key).startswith("settings:"):
            key = None
        self.alert = self.volume = None
        self.alert_timer.stop()
        self.is_expanded = True
        ids = [m.id for m in self.enabled()]
        self.switch(key if key in ids else self.current if self.current in ids else self._first_module())
        self.view.hide()
        self.snapshot = self._grab_page()
        self._animate()

    def collapse(self):
        if not self.is_expanded:
            return
        module = self.modules.get(self.current)
        self.snapshot = self._grab_page()
        self.is_expanded, self.last_open = False, time.time()
        self._after = []
        self.view.hide()
        if module:
            module.closed()
        self.line = compact.content(self.hub)
        self.fade = 1.0
        self._aim()
        self.motion.start()

    def _set_pinned(self, on):
        self.pinned = on

    def tuck(self):
        """Shrink away until the tray icon or the shortcut calls the island back."""
        self.collapse()
        self.tucked = True
        self._aim()

    def untuck(self):
        if self.tucked or not self.isVisible():
            self.tucked = self.fullscreen = False
            self.show()
            self._aim()

    def toggle(self):
        self.untuck() if self.tucked else self.tuck()

    def apply_look(self):
        use_theme(self.config.get("theme"))
        self.setStyleSheet(stylesheet())
        if self.nav.dots != bool(self.config.get("page_dots")):
            self.nav.hide()
            self.nav.deleteLater()
            self.nav = NavBar(bool(self.config.get("page_dots")))
            self.nav.setParent(self.page)
            self._connect_nav()
            self.nav.keep.setChecked(self.pinned)
            self.nav.show()
        self.modules["agents"]._key = self.modules["activities"]._ids = None  # their rows hold theme colours
        for m in self.modules.values():
            if hasattr(m, "refresh"):
                m.refresh()
        self.nav.show_tabs(self.tabs(), self.current)
        self.place()
        self._aim()
        self.motion.start()
        for w in self.findChildren(QWidget):
            w.update()

    # ------------------------------------------------------------ pointer and keys

    def _hit(self, pos):
        return self._path(self.island_rect())[0].contains(pos) or any(
            r.contains(pos) for r, _ in self.bubble_rects().values())

    def _poll(self):
        if not self.isVisible():
            return
        pos = QPointF(self.mapFromGlobal(QCursor.pos()))
        inside = self._hit(pos)
        if inside == self._through or self._through is None:
            self._through = not inside
            windows_shell.set_click_through(self.winId(), not inside)
        on_island = self.island_rect().contains(pos) or self.drag is not None
        if on_island:
            self.leave_timer.stop()
            if not self.is_expanded and self.config.get("expand_on_hover") and not self.hover_timer.isActive() \
                    and self.drag is None and not self.tucked:
                self.hover_timer.start(int(self.config.get("hover_delay_ms")))
        else:
            self.hover_timer.stop()
            if self.is_expanded and not self.leave_timer.isActive():
                self.leave_timer.start(int(self.config.get("collapse_delay_ms")))

    def _held_open(self):
        typing = self.isActiveWindow() and isinstance(QApplication.focusWidget(), QLineEdit)
        return bool(self.pinned or typing or QApplication.activePopupWidget() or QApplication.activeModalWidget()
                    or QApplication.mouseButtons() != Qt.MouseButton.NoButton)

    def _leave(self):
        if self.is_expanded and not self._held_open():
            self.collapse()

    def wheelEvent(self, e):
        d = e.angleDelta().y()
        if self.is_expanded and self.current and d:
            ids = [t.id for t in self.tabs()]
            i = ids.index(self.current) + (-1 if d > 0 else 1)
            if 0 <= i < len(ids):
                self.switch(ids[i])

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.nav.keep.setChecked(False)
            self.pinned = False
            self.collapse()
        else:
            super().keyPressEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.RightButton:
            return self._menu(e.globalPosition().toPoint())
        for r, b in self.bubble_rects().values():
            if r.contains(e.position()):
                return self.open_module(b["module"])
        if e.button() == Qt.MouseButton.LeftButton and self.island_rect().contains(e.position()):
            self.hover_timer.stop()
            self.drag = (e.globalPosition().toPoint(), self.pos(), False, self.offset)

    def mouseMoveEvent(self, e):
        if not self.drag:
            return
        start, origin, moved, offset = self.drag
        d = e.globalPosition().toPoint() - start
        if moved or d.manhattanLength() > 6:
            self.drag = (start, origin, True, offset)
            top = offset + (-d.y() if self.at_bottom else d.y())
            self.drag_offset = 0 if top < 4 or (self.notch and top < 16) else min(max(LOWEST, offset), top)
            self.move(origin.x() + d.x(), self._window_y(self.target_screen()))
            self.update()

    def mouseReleaseEvent(self, e):
        if not self.drag:
            return
        moved, self.drag = self.drag[2], None
        if moved:
            offset = self.x() + CANVAS_W // 2 - self.target_screen().geometry().center().x()
            self.config.set("x_offset", 0 if abs(offset) < 60 else offset)
            top, self.drag_offset = self.drag_offset, None
            if top or not self.notch:  # a notch stays one until it is pulled down
                self.config.set("notch_mode", False)
                self.config.set("anchor_top_offset", top)
            self.place()
        elif not self.is_expanded:
            alert = self.alert
            if alert and (alert.get("action") or str(alert.get("module")).startswith("settings:")):
                self._alert_over()
                self.hub.open_alert(alert)
            else:
                self.expand()

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() and e.source() is None and "shelf" not in self.config.get("disabled_modules"):
            e.acceptProposedAction()
            self.open_module("shelf")

    def dropEvent(self, e):
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if paths:
            e.setDropAction(Qt.DropAction.CopyAction)
            e.accept()
            self.modules["shelf"].add(paths)

    # ------------------------------------------------------------ menu

    def _menu(self, pos):
        menu = QMenu(self)
        self.fill_menu(menu)
        menu.exec(pos)

    def fill_menu(self, menu):
        t = theme()
        menu.setStyleSheet(stylesheet())

        def add(text, icon, fn, checked=None):
            a = menu.addAction(icons.icon(icon, t["muted"]), text)
            if checked is not None:
                a.setCheckable(True)
                a.setChecked(checked)
            a.triggered.connect(lambda _=False: fn())
        add(tr("Ask AI"), "chat", self.open_ask)
        add(tr("Ask about my screen"), "camera", lambda: self.open_module(
            "ask", lambda: self.hub.ai.analyze_screen(screen=self.screen())))
        add(tr("Find on screen"), "search", self.hub.find_requested.emit)
        menu.addSeparator()
        themes = menu.addMenu(icons.icon("palette", t["muted"]), tr("Theme"))
        themes.setStyleSheet(stylesheet())
        for key, val in THEMES.items():
            a = themes.addAction(tr(val["name"]))
            a.setCheckable(True)
            a.setChecked(key == self.config.get("theme"))
            a.triggered.connect(lambda _=False, k=key: self.set_theme(k))
        add(tr("Focus mode"), "moon", lambda: self.hub.alerts.set_focus_mode(not self.config.get("focus_mode")),
            bool(self.config.get("focus_mode")))
        add(tr("Hide the Windows taskbar"), "dock", self._toggle_taskbar, self.hub.taskbar.is_autohide_enabled())
        if self.config.get("x_offset") or self.offset > FLOAT:
            add(tr("Move back to the center"), "sync", self._recenter)
        menu.addSeparator()
        add(tr("Show the island") if self.tucked else tr("Hide the island"), "minus", self.toggle)
        add(tr("Settings"), "settings", lambda: self.hub.settings_requested.emit(""))
        add(tr("Quit"), "close", QApplication.quit)

    def _recenter(self):
        self.config.set("x_offset", 0)
        self.config.set("anchor_top_offset", min(FLOAT, self.config.get("anchor_top_offset")))
        self.place()

    def _toggle_taskbar(self):
        self.hub.taskbar.set_autohide(not self.hub.taskbar.is_autohide_enabled())

    def set_theme(self, key):
        self.config.set("theme", key)
        self.hub.look_changed.emit()
