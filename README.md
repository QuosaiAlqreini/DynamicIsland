# Dynamic Island for Windows

A Dynamic Island for Windows 10 and 11, written in Python and PyQt6. It rests at the top of the screen as a small pill with whatever matters now: the track that is playing, the coding agent that is working, a download, or the time. Hover over it and it opens.

![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776ab) ![PyQt6](https://img.shields.io/badge/UI-PyQt6-41cd52) ![Windows 10 and 11](https://img.shields.io/badge/Windows-10%20%7C%2011-0078d4) ![License: MIT](https://img.shields.io/badge/License-MIT-purple)

<p align="center"><img src="docs/screenshots/compact-music.png" width="640" alt="The closed island showing a song"></p>
<p align="center"><img src="docs/screenshots/music.png" width="640" alt="The music panel"></p>

| | |
|---|---|
| ![Answering a permission request](docs/screenshots/agents-permission.png) | ![Calendar](docs/screenshots/calendar.png) |
| ![Weather](docs/screenshots/weather.png) | ![System monitor](docs/screenshots/system.png) |
| ![Bluetooth devices](docs/screenshots/devices.png) | ![The Bluetooth panel in Arabic](docs/screenshots/devices-arabic.png) |
| ![Live activities](docs/screenshots/activities.png) | ![Light theme](docs/screenshots/music-light.png) |

The screenshots show sample data.

## Quick start

You need Windows 10 or 11 and Python 3.10 or newer.

```bash
git clone https://github.com/QuosaiAlqreini/DynamicIsland.git
cd DynamicIsland
pip install -r requirements.txt
python app.py
```

Or double-click `run.bat`, which installs the packages and starts the island without a console window.

## Modules

Reorder, pin or turn off any of them in **Settings > Modules**. The grid button on the island opens the launcher with all of them.

| Module | What it does |
|---|---|
| Music | Artwork, seek, controls and volume for whatever plays on Windows. Bars that follow the sound. Synced lyrics (off by default). |
| AI Agents | Claude Code and Codex sessions, tokens per day, and Claude Code's permission requests with Allow, Always allow and Deny. |
| Ask AI | Chat with Gemini, Claude, OpenAI, Ollama or your Claude Code login. It can look at your screen when you ask. |
| Weather | The next hours and 7 days, with a rain alert. |
| Clock & calendar | A month view, plus your events from iCal links (Google, Outlook, Apple) with a button to join the call. |
| System monitor | CPU, memory, GPU, battery and network, with a graph. Warns when CPU or memory stays full. |
| Bluetooth | What is connected and its battery, with alerts when a device connects, disconnects or runs low (20% and 10%). |
| Live activities | Progress from your own scripts and builds. |
| Inbox | Alerts you missed. |
| Shelf | Drop files on the island and drag them out later. |
| Clipboard | The last 20 things you copied. |
| GitHub | Pull requests, issues, commits and releases of public repositories. |
| Water | A daily goal and reminders. |
| Quick tools | Volume, screenshot, terminal, Task Manager and focus mode. |

**Find on screen** (`Ctrl+Alt+F`) reads the text on your screen with Windows' own OCR and highlights what you search for.

## Controls

| Action | How |
|---|---|
| Open | Hover over the pill (or click, if you turn hovering off) |
| Keep it open | The pin button |
| Move it | Drag the pill up, down or along the edge. It sticks to the top edge and to the center. |
| Ask AI | `Ctrl+Alt+Space` |
| Find on screen | `Ctrl+Alt+F` |
| Hide or show | `Ctrl+Alt+I` |
| Menu | Right-click the island or its tray icon |

It hides while a fullscreen app is in front.

## Look

There are five themes: Obsidian, Cyberpunk, Nord, Glassmorphism and Porcelain Light. In **Settings > Appearance** you can also choose the rim, how much of the desktop shows through, and notch mode, which hangs the island from the top edge.

## Languages

English, Spanish, French, German, Brazilian Portuguese and Arabic, which runs from right to left. The island follows the language of Windows, and **Settings > General** changes it.

To add or correct one, edit `locales/<code>.json`. The English text is the key. A new language also needs a line in `LANGUAGES` in `i18n.py`.

## Updates

The island looks for a newer version twice a day and shows an alert. **Settings > About** installs it and restarts, and can also install updates by itself.

- A copy made with `git clone` is fast-forwarded. It has to be on `main` without changes of its own.
- A downloaded copy gets its files replaced. The old ones are kept in `~/.dynamic_island/backup-<version>`.

To publish an update, raise `APP_VERSION` in `config.py` on `main`.

## Bluetooth batteries

The level is the one Windows itself knows, so a device shows one only if Windows Settings does too. Mice and headsets that use their own USB receiver are not Bluetooth devices and do not appear.

## Asking AI

Open **Settings > AI**, choose where answers come from, paste a key if one is needed, and press **Test connection**.

- **Google Gemini** has a free tier. Create a key in [Google AI Studio](https://aistudio.google.com/app/apikey).
- **Anthropic Claude** and **OpenAI** use your API key and bill per use.
- **Ollama** runs on your PC, free and private.
- **Claude Code** uses the login of the `claude` command, so it needs no key.

## Claude Code integration

Turn it on in **Settings > AI > Agents**. It adds hooks to `~/.claude/settings.json` after making a backup, and turning it off removes only those hooks. Restart sessions that were already open.

If the island isn't running, or you don't answer, Claude Code asks in the terminal as usual.

## Local API

Scripts on your PC can show alerts and progress through `http://127.0.0.1:5199`. Requests from web pages are refused. Set `DYNAMIC_ISLAND_PORT` to use another port, or turn the API off in **Settings > Alerts**.

| Route | What it does |
|---|---|
| `POST /notify` | Shows an alert |
| `POST /activity` | Creates or updates an activity |
| `DELETE /activity/{id}` | Removes one |
| `GET /status` | What the island shows now |

Send a `title` or a `progress` (0 to 1). Optional: `id`, `subtitle`, `icon`, `color` (`#rrggbb`), `duration` in seconds, `priority` (0 to 99), `action` (a link) and `expand`.

```powershell
$body = @{ id = "build"; title = "Building"; subtitle = "Step 4 of 9"; progress = 0.42 } | ConvertTo-Json
Invoke-RestMethod http://127.0.0.1:5199/activity -Method Post -Body $body -ContentType application/json
```

## A cleaner taskbar

**Settings > Taskbar** hides the Windows taskbar until you point at the bottom edge. It also has styles to copy into [Windhawk's Windows 11 Taskbar Styler](https://windhawk.net/mods/windows-11-taskbar-styler): a floating dock, translucent glass, or no clock and tray.

## Privacy

- Settings are kept in `~/.dynamic_island/config.json`. That includes your API keys, in plain text.
- The clipboard history stays in memory and skips what password managers mark as secret.
- Agent sessions are read from Claude Code's and Codex's own files on your PC, and nothing from them is sent anywhere.
- The update check asks GitHub for the newest version number. Turn it off in **Settings > About**.
- These modules contact outside services once you set them up: Weather (Open-Meteo), GitHub, your calendar links, lyrics (LRCLIB gets the title and artist), and the AI provider you choose.

## Development

```bash
python -m pytest tests
python tools/preview.py preview porcelain es
```

The second command draws every panel with sample data into the `preview` folder. It also works on Linux and macOS.

```
app.py              Start, tray icon, shortcuts
island_window.py    The window, its springs and mouse handling
hub.py              Creates the services and connects them
styles.py           Themes and the stylesheet
config.py           Settings
i18n.py             Translations, with the texts in locales/
modules/            One file per panel
services/           Media, agents, AI, weather, Bluetooth, updates, local API and the rest
ui/                 Widgets, surfaces, icons, navigation, settings window
```

## Credits

The feature set was inspired by [windows-island](https://github.com/HeyyCzer/windows-island) by HeyyCzer. This project is a separate implementation and contains none of its code.

## License

MIT. Created by [Quosai Alqreini](https://github.com/QuosaiAlqreini).
