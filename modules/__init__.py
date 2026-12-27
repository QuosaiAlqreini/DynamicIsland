"""One class per module. The order here is only the default; people can change it in Settings."""
from modules.activity import ActivitiesModule, InboxModule
from modules.agents import AgentsModule
from modules.ask import AskModule
from modules.calendar import CalendarModule
from modules.clipboard import ClipboardModule
from modules.devices import DevicesModule
from modules.github import GitHubModule
from modules.hydration import HydrationModule
from modules.music import MusicModule
from modules.shelf import ShelfModule
from modules.system import SystemModule
from modules.tools import ToolsModule
from modules.weather import WeatherModule

MODULES = {m.id: m for m in (
    MusicModule, AgentsModule, AskModule, WeatherModule, CalendarModule, SystemModule, DevicesModule, ActivitiesModule,
    InboxModule, ShelfModule, ClipboardModule, GitHubModule, HydrationModule, ToolsModule)}
