from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QColor, QLinearGradient, QPainterPath
from PyQt6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from i18n import tr
from modules.base import Module
from ui.widgets import Button, clock, label, paint_well, painter

WATER = "#4db4f5"


class Glasses(QWidget):
    def __init__(self):
        super().__init__()
        self.count = self.goal = 0
        self.setFixedHeight(42)

    def set(self, count, goal):
        if (count, goal) != (self.count, self.goal):
            self.count, self.goal = count, goal
            self.update()

    def paintEvent(self, e):
        p, n = painter(self), max(1, min(16, self.goal))
        step = min(34.0, self.width() / n)
        for i in range(n):
            x, w = i * step, step - 8
            glass = QPainterPath()
            glass.moveTo(x, 2)
            glass.lineTo(x + w, 2)
            glass.lineTo(x + w * .86, 38)
            glass.lineTo(x + w * .14, 38)
            glass.closeSubpath()
            p.save()
            p.setClipPath(glass)
            paint_well(p, QRectF(x, 2, w, 36), 3)
            if i < self.count:
                g = QLinearGradient(0, 9, 0, 38)
                g.setColorAt(0, QColor(WATER).lighter(125))
                g.setColorAt(1, QColor(WATER).darker(130))
                p.fillRect(QRectF(x, 9, w, 30), g)
            p.restore()


class HydrationModule(Module):
    id, title, icon = "hydration", "Water", "drop"
    TINT = WATER
    HEIGHT = 128

    def __init__(self, hub):
        super().__init__(hub)
        self.service = hub.hydration
        row = QHBoxLayout()
        row.setSpacing(20)
        self.box.addLayout(row)
        left = QVBoxLayout()
        left.setSpacing(2)
        self.big, self.note = label("", "figure"), label("", "muted")
        self.glasses = Glasses()
        left.addStretch()
        left.addWidget(self.big)
        left.addWidget(self.note)
        left.addSpacing(8)
        left.addWidget(self.glasses)
        left.addStretch()
        row.addLayout(left, 1)
        right = QVBoxLayout()
        right.setSpacing(8)
        self.drink = Button(tr("I had a glass"), "drop", kind="accent")
        self.drink.clicked.connect(lambda: self.service.drink())
        self.undo = Button(tr("Undo"), kind="ghost")
        self.undo.clicked.connect(lambda: self.service.drink(-1))
        self.toggle = Button("")
        self.toggle.clicked.connect(lambda: self.service.set_enabled(not self.service.enabled))
        right.addStretch()
        for b in (self.drink, self.toggle, self.undo):
            right.addWidget(b)
        right.addStretch()
        row.addLayout(right)
        self.service.changed.connect(self.refresh)
        self.refresh()

    def refresh(self):
        s, goal = self.service, self.config.get("hydration_goal")
        litres = max(0, goal - s.count) * self.config.get("hydration_glass_ml") / 1000
        self.big.setText(tr("{n} of {goal} glasses", n=s.count, goal=goal))
        goal_text = tr("Goal reached") if s.count >= goal else tr("{n} L to go", n=f"{litres:.2g}")
        self.note.setText(
                          tr("{text}  ·  next reminder in {time}", text=goal_text, time=clock(s.left()))
                          if s.enabled and s.count < goal else goal_text)
        self.toggle.setText(tr("Pause reminders") if s.enabled else tr("Remind me"))
        self.undo.setEnabled(s.count > 0)
        self.glasses.set(s.count, goal)
