import copy
import json
import os
from pathlib import Path

APP_VERSION = "2.1.0"  # raising this on the main branch is what offers people an update
CONFIG_DIR = Path.home() / ".dynamic_island"
CONFIG_FILE = CONFIG_DIR / "config.json"

ALL_MODULES = [
    "music", "agents", "ask", "weather", "calendar", "system", "devices", "activities", "inbox",
    "shelf", "clipboard", "github", "hydration", "tools",
]

DEFAULT_CONFIG = {
    "language": "",  # empty: the language of Windows
    # Look
    "theme": "obsidian",
    "rim": "hairline",
    "rim_glow": False,
    "rim_animated": False,
    "translucency": 0,
    "notch_mode": False,
    "position": "top",
    "monitor": "",
    "x_offset": 0,
    "anchor_top_offset": 8,
    "clock_at_rest": True,
    "clock_24h": True,
    "page_dots": False,
    "bubbles": True,
    # Behaviour
    "expand_on_hover": True,
    "hover_delay_ms": 120,
    "collapse_delay_ms": 350,
    "hide_in_fullscreen": True,
    "hotkeys_enabled": True,
    "focus_mode": False,
    "quiet_enabled": False,
    "quiet_start": "22:00",
    "quiet_end": "08:00",
    "quiet_days": [0, 1, 2, 3, 4, 5, 6],
    "quiet_allow_permissions": True,
    # Modules
    "module_order": list(ALL_MODULES),
    "pinned_modules": ["music", "agents", "ask", "weather", "calendar", "system", "devices", "tools"],
    "disabled_modules": [],
    "last_module": "music",
    "lyrics_enabled": False,
    "weather_place": None,
    "weather_fahrenheit": False,
    "weather_rain_alerts": True,
    "github_repos": [],
    "github_alerts": True,
    "calendar_urls": [],
    "hydration_enabled": False,
    "hydration_interval_min": 60,
    "hydration_goal": 8,
    "hydration_glass_ml": 250,
    "hydration_date": "",
    "hydration_count": 0,
    "clipboard_enabled": True,
    "clipboard_alerts": True,
    "shelf_items": [],
    "system_alerts": True,
    "bluetooth_alerts": True,
    "bluetooth_battery_alerts": True,
    "agent_alerts": True,
    "local_api_enabled": True,
    # Updates
    "update_check": True,
    "update_auto": False,
    "update_seen": "",
    # AI
    "ai_provider": "gemini",
    "gemini_api_key": "",
    "claude_api_key": "",
    "openai_api_key": "",
    "ollama_url": "http://localhost:11434",
    "gemini_model": "gemini-flash-latest",
    "claude_model": "claude-sonnet-5-6",
    "openai_model": "gpt-4o-mini",
    "ollama_model": "llama3.2-vision",
    "ai_vision_enabled": True,
    "ai_auto_capture_screen": False,
    # Windows taskbar
    "taskbar_autohide_macbook": False,
}


class ConfigManager:
    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._load()
        return cls._instance

    def _load(self):
        self.data = copy.deepcopy(DEFAULT_CONFIG)
        try:
            CONFIG_DIR.mkdir(parents=True, exist_ok=True)
            stored = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            if isinstance(stored, dict):
                self.data.update(stored)
        except FileNotFoundError:
            pass
        except (OSError, ValueError):
            # Keep the unreadable file so that nobody loses an API key to a stray comma.
            try:
                CONFIG_FILE.replace(CONFIG_FILE.with_suffix(".broken.json"))
            except OSError:
                pass
        # Modules added by an update appear at the end of an order saved earlier.
        order = [m for m in self.data["module_order"] if m in ALL_MODULES]
        self.data["module_order"] = order + [m for m in ALL_MODULES if m not in order]

    def get(self, key, default=None):
        if key in self.data:
            return self.data[key]
        return DEFAULT_CONFIG.get(key) if default is None else default

    def set(self, key, value):
        if self.data.get(key) == value and key in self.data:
            return
        self.data[key] = value
        self.save()

    def save(self):
        tmp = CONFIG_FILE.with_suffix(".tmp")
        try:
            tmp.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
            os.replace(tmp, CONFIG_FILE)
        except OSError as e:
            print(f"Error saving config: {e}")
