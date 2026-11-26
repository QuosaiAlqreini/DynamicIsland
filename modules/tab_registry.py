"""Tab keys -> (icon, label, tooltip). Order here is the default display order."""
TAB_REGISTRY = {
    "home": ("🏠", "Home", "Dashboard: your AI, music, focus, time, settings"),
    "media": ("🎵", "Media", "Media controls"),
    "agents": ("👾", "Robo", "Robo the AI: ask anything, see the screen, fix clipboard code; follow Claude Code / Codex"),
    "shelf": ("📥", "Shelf", "Dropped files + clipboard history"),
    "tasks": ("✅", "Tasks", "To-do list with timed reminders"),
    "notes": ("📝", "Notes", "Quick scratchpad"),
    "focus": ("⏱️", "Focus", "Focus timer + build tracker"),
    "day": ("💧", "Day", "Water tracker and prayer times"),
    "keys": ("⌨️", "Keys", "Automations: hotkeys, hotstrings, laptop toggles"),
    "info": ("ℹ️", "Info", "Your own info: world clocks, countdowns, command output"),
    "system": ("⚡", "Sys", "System telemetry"),
    "tools": ("🛠️", "Tools", "Launchers & utilities"),
}
DEFAULT_TABS = ["home", "agents", "media", "shelf", "tasks", "notes", "focus", "day", "keys", "system", "tools"]

# The bottom bar shows these groups (at most 6, always with names). A group with more than one
# page shows small switches at the top: e.g. Day -> Today · Tasks · Focus.
# (group key, icon, name, [(page key, short name), ...])
TAB_GROUPS = [
    ("home", "🏠", "Home", [("home", "Home")]),
    ("agents", "👾", "Robo", [("agents", "Robo")]),
    ("media", "🎵", "Media", [("media", "Media")]),
    ("shelf", "📥", "Shelf", [("shelf", "Files & clipboard"), ("notes", "Notes")]),
    ("day", "🗓️", "Day", [("day", "Today"), ("tasks", "Tasks"), ("focus", "Focus")]),
    ("more", "⋯", "More", [("keys", "Shortcuts"), ("tools", "Tools"), ("system", "System"),
                           ("info", "My info")]),
]
GROUP_OF = {page: g for g, _i, _n, pages in TAB_GROUPS for page, _l in pages}


def visible_groups(visible_keys):
    """[(group key, icon, name, [(page, short name), ...])] for the pages the user shows.
    Groups come in the order their first page appears in visible_keys (Customize order);
    pages inside a group keep the group's own order (Today before Tasks before Focus)."""
    order = []
    for key in visible_keys:
        g = GROUP_OF.get(key)
        if g and g not in order:
            order.append(g)
    out = []
    for g in order:
        _g, icon, name, pages = next(x for x in TAB_GROUPS if x[0] == g)
        shown = set(visible_keys)
        members = [(k, label) for k, label in pages if k in shown]
        out.append((g, icon, name, members))
    return out
