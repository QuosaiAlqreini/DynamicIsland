"""Themes and the one stylesheet of the app.

Every surface is lit from above: `top` is the lit edge of the island and `bottom`
the shaded one, cards are raised (`card_hi` to `card_lo`) and tracks are sunken (`well`).
"""

THEMES = {
    "obsidian": {
        "name": "Obsidian Dark", "light": False,
        "top": "#24262c", "bottom": "#0d0e11",
        "card_hi": "#32353d", "card_lo": "#22242a", "well": "#0a0b0d",
        "text": "#f4f5f7", "muted": "#a9adb8", "faint": "#7d828e",
        "accent": "#5fd0e6", "accent2": "#a58bf5", "on_accent": "#06222a",
        "danger": "#ff6b63", "warning": "#f7b955", "success": "#5fd394",
    },
    "cyberpunk": {
        "name": "Cyberpunk Neon", "light": False,
        "top": "#2b1546", "bottom": "#0c0518",
        "card_hi": "#3d2160", "card_lo": "#281343", "well": "#080311",
        "text": "#fdf7ff", "muted": "#c9a9ea", "faint": "#9a78c0",
        "accent": "#ff4d9d", "accent2": "#2ff0d5", "on_accent": "#2b0016",
        "danger": "#ff5470", "warning": "#ffd84d", "success": "#2ff0b4",
    },
    "nord": {
        "name": "Nord Arctic", "light": False,
        "top": "#3b4354", "bottom": "#20252f",
        "card_hi": "#4a5468", "card_lo": "#373f4f", "well": "#191d25",
        "text": "#eceff4", "muted": "#c0c8d6", "faint": "#949eb0",
        "accent": "#88c0d0", "accent2": "#b48ead", "on_accent": "#14262c",
        "danger": "#e0808a", "warning": "#ebcb8b", "success": "#a3be8c",
    },
    "glassmorphic": {
        "name": "Glassmorphism", "light": False,
        "top": "#2c3a55", "bottom": "#111a2e",
        "card_hi": "#3d4d6c", "card_lo": "#2a3752", "well": "#0a101e",
        "text": "#f4f8ff", "muted": "#b0bfd8", "faint": "#8392ae",
        "accent": "#6cc3ff", "accent2": "#9b9cff", "on_accent": "#04202f",
        "danger": "#ff8080", "warning": "#fbc65a", "success": "#54dba4",
    },
    "porcelain": {
        "name": "Porcelain Light", "light": True,
        "top": "#ffffff", "bottom": "#e6e9ef",
        "card_hi": "#ffffff", "card_lo": "#f3f5f8", "well": "#d3d8e1",
        "text": "#171a21", "muted": "#505867", "faint": "#6b7382",
        "accent": "#1f5fe0", "accent2": "#7a3fd6", "on_accent": "#ffffff",
        "danger": "#c9302c", "warning": "#a86200", "success": "#107a4d",
    },
}

# Gradient rims around the island. "hairline" is only the light catching the edge.
RIMS = {
    "hairline": ("Hairline", []),
    "aurora": ("Aurora", ["#3ee6a8", "#4aa8ff", "#8a6bff", "#3ee6a8"]),
    "sunset": ("Sunset", ["#ffb648", "#ff6a5b", "#d5579c", "#ffb648"]),
    "ocean": ("Ocean", ["#52e0e0", "#2f7dff", "#2747c9", "#52e0e0"]),
    "ember": ("Ember", ["#e9855f", "#f3c08a", "#b85539", "#e9855f"]),
    "prism": ("Prism", ["#ff9a4a", "#ff5b8a", "#a56bff", "#4aa8ff", "#ff9a4a"]),
    "mono": ("Mono", ["#c8ccd4", "#666b76", "#c8ccd4"]),
}

FONT = '"Segoe UI Variable Text", "Segoe UI", "Inter", sans-serif'
FONT_FAMILIES = ["Segoe UI Variable Text", "Segoe UI", "Inter"]
MONO_FAMILIES = ["Cascadia Mono", "Consolas", "JetBrains Mono"]

_current = THEMES["obsidian"]


def get_theme(theme_name="obsidian"):
    return THEMES.get(theme_name, THEMES["obsidian"])


def theme():
    """The theme in use. Painted widgets read it each time they paint."""
    return _current


def use_theme(name):
    global _current
    _current = get_theme(name)
    return _current


def stylesheet():
    t = _current
    hover = "rgba(0,0,0,0.06)" if t["light"] else "rgba(255,255,255,0.09)"
    line = "rgba(0,0,0,0.14)" if t["light"] else "rgba(255,255,255,0.12)"
    return f"""
    * {{ font-family: {FONT}; font-size: 13px; color: {t['text']}; }}
    QLabel {{ background: transparent; }}
    QLabel[role="display"] {{ font-size: 40px; font-weight: 600; }}
    QLabel[role="figure"] {{ font-size: 26px; font-weight: 600; }}
    QLabel[role="title"] {{ font-size: 17px; font-weight: 600; }}
    QLabel[role="strong"] {{ font-weight: 600; }}
    QLabel[role="muted"] {{ color: {t['muted']}; }}
    QLabel[role="small"] {{ color: {t['muted']}; font-size: 12px; }}
    QLabel[role="warning"] {{ color: {t['warning']}; font-size: 12px; }}
    QLabel[role="danger"] {{ color: {t['danger']}; font-size: 12px; }}
    QLabel[role="success"] {{ color: {t['success']}; font-size: 12px; }}
    QLabel[role="code"] {{ font-family: "Cascadia Mono", Consolas, "JetBrains Mono"; font-size: 12px; }}
    QLineEdit, QPlainTextEdit, QTextBrowser {{
        background: transparent; border: none; padding: 0;
        selection-background-color: {t['accent']}; selection-color: {t['on_accent']};
    }}
    QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
    QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}
    QScrollBar::handle:vertical {{ background: {line}; border-radius: 2px; min-height: 28px; }}
    QScrollBar::handle:vertical:hover {{ background: {t['faint']}; }}
    QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{
        background: transparent; height: 0; width: 0; }}
    QToolTip {{ background: {t['card_lo']}; color: {t['text']}; border: 1px solid {line}; padding: 4px 7px; }}
    QMenu {{ background: {t['card_lo']}; border: 1px solid {line}; border-radius: 10px; padding: 6px; }}
    QMenu::item {{ padding: 7px 26px 7px 12px; border-radius: 6px; }}
    QMenu::item:selected {{ background: {hover}; }}
    QMenu::separator {{ height: 1px; background: {line}; margin: 5px 8px; }}
    QDialog {{ background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 {t['top']}, stop:1 {t['bottom']}); }}
    QComboBox, QTimeEdit {{
        background: {t['well']}; border: 1px solid {line}; border-radius: 9px; padding: 6px 10px; min-height: 20px; }}
    QComboBox:focus, QTimeEdit:focus {{ border-color: {t['accent']}; }}
    QComboBox::drop-down {{ border: none; width: 22px; }}
    QComboBox QAbstractItemView {{
        background: {t['card_lo']}; border: 1px solid {line}; outline: none;
        selection-background-color: {hover}; selection-color: {t['text']}; }}
    QListWidget {{ background: transparent; border: none; outline: none; }}
    QListWidget::item {{ padding: 9px 12px; border-radius: 9px; }}
    QListWidget::item:selected {{ background: {hover}; color: {t['text']}; }}
    """
