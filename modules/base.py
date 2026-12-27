from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QVBoxLayout, QWidget

from styles import theme


class Module(QWidget):
    """A tab of the island. `HEIGHT` is the height of its content, without the tab bar."""
    id = title = icon = ""
    TINT = None      # a hex colour, or the name of a theme colour
    HEIGHT = 180
    height_changed = pyqtSignal()
    state_changed = pyqtSignal()  # busy or tint

    def __init__(self, hub):
        super().__init__()
        self.hub = hub
        self.config = hub.config
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.box.setSpacing(10)

    def content_height(self):
        return self.HEIGHT

    def busy(self):
        """True when something is going on, which puts a dot on the tab."""
        return False

    def tint(self):
        """The colour of the light inside the island while this tab is open."""
        c = self.TINT or "accent"
        return theme().get(c, c)

    def opened(self):
        pass

    def closed(self):
        pass
