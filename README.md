# MagicMirror

MagicMirror is a configurable smart mirror dashboard built with Python and PySide6. It supports live or static backgrounds, draggable overlay widgets, local desktop configuration, and a built-in web manager for remote control on your network.

![MagicMirror application preview](resources/screenshot.png)

## Quick Start

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python Main.py
```

The application creates `config.json` the first time it saves its settings. A webcam is not required unless camera background mode is selected.

## Current Feature Set

- Background modes:
  - solid color
  - camera input
  - image
  - local video
  - YouTube video
- Display controls:
  - fullscreen mode
  - mirrored video
  - 0 / 90 / 180 / 270 degree rotation
  - fill or fit scaling
  - brightness and blur controls
  - background dimming overlay
- Layout management:
  - drag widgets in edit mode
  - smooth corner resizing with stationary neighbors and overlap limits; press `Esc` to cancel a resize
  - automatic spacing prevents widget overlap as content or screen size changes; crowded layouts scale down to fit
  - per-widget anchor, size, z-index, lock, and grouping
  - multiple layout pages: `default`, `morning`, `evening`, `work`, `photo-frame`
  - conditional widget visibility rules by time/day/background mode
  - grid snapping and guides for widget edges and centers
  - Ctrl+click to select several widgets, then use Arrange selection to align or space them
  - arrow keys move selected widgets by one pixel; Shift+arrows move ten pixels
- Configuration workflows:
  - desktop settings panel with live updates
  - web manager with live preview and remote widget editing
  - save/load profiles from `profiles/`
  - save/apply/remove templates from `templates/`
  - theme and readability presets
  - low power mode and optional auto relaunch on crash

## Included Widgets

- `time`
- `date`
- `worldclock`
- `calendar`
- `ical`
- `dailyagenda`
- `commute`
- `weatherforecast`
- `rss`
- `sports`
- `stock`
- `history`
- `countdown`
- `quotes`
- `system`
- `ip`
- `moon`
- `photomemories`
- `flightboard`
- `energyprice`
- `package`
- `sunrisesunset`
- `astronomy`

## Requirements

- Python 3.10+
- Windows is the primary tested environment in this repo
- Webcam is optional and only needed for camera background mode

## Installation

Create and activate a virtual environment, then install the pinned dependencies:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Notes:

- `yt-dlp` is required for YouTube background playback.
- `psutil` enables the `system` widget.
- The app uses several external APIs depending on which widgets you enable.

## Run

```powershell
python Main.py
```

## Basic Usage

| Action | Control |
| --- | --- |
| Reveal local controls | Move the pointer |
| Open settings | `S` |
| Toggle edit mode | `E` |
| Undo or redo a layout change | `Ctrl+Z` / `Ctrl+Y` |
| Toggle fullscreen | `F11` |
| Exit fullscreen | `Esc` |
| Open the web manager | `http://localhost:815` when enabled |

## Configuration

Primary config is stored in `config.json`.

Supporting folders:

- `profiles/`: saved profile snapshots
- `templates/`: saved widget/layout templates
- `resources/`: icons and images, other related files.

Most settings can be changed from either the desktop UI or the web manager, including:

- background source and playback settings
- widget list and per-widget settings
- page assignment and visibility rules
- fonts, colors, scaling, and presets
- performance and web management options
- remote audio receivers and their status

`config.json`, saved profiles, and user-created templates may contain private URLs, API keys, tracking numbers, or access tokens. Keep these files out of public repositories and backups that are shared with others.

## Calendar setup and connection interruptions

Choose **General → Default timezone** in the desktop app, or **Display → Default timezone** in the web manager. Calendar widgets can use that timezone or keep an explicit override. Existing overrides are preserved. **Test calendar** previews up to eight events in the next 30 days without saving settings.

When a feed update fails, widgets retain their last successful content for the current session and show an **Offline · Updated …** notice. Month calendars show that notice in their title. **Refresh now** retries immediately without adding another scheduled update. Changing a feed clears its retained content; retained information is not an offline archive across application restarts.

## Widget/API Notes

- `stock` uses Financial Modeling Prep and expects `FMP_API_KEY` in the environment.
- `package` uses AfterShip and needs an API key in widget settings.
- `weatherforecast`, `sunrisesunset`, and `astronomy` rely on network lookups.
- `sports` uses ESPN public scoreboard endpoints.
- `history` uses the MuffinLabs history API.

## Web Manager

The built-in web manager is the recommended way to maintain an installed mirror. It provides:

- live preview
- remote widget dragging and corner resizing, with collision feedback
- layout undo/redo, alignment, and equal spacing; use Select multiple on touch screens
- calendar name, URL, and color fields with a Test calendar preview before saving
- Refresh now controls for individual widgets
- remote editing of general, appearance, widget, template, and profile settings
- a diagnostics view with widget refresh status

Credentials and private calendar URLs are redacted from browser-visible state. Non-loopback access automatically requires a token, but the server still uses HTTP and is intended for trusted local networks. Do not expose it directly to the public internet.

## Remote Audio

Open **Settings → Remote Audio** in the desktop app or web manager to let devices on the same local network play through the mirror computer's default audio output. Both receivers are off by default. Each has an on/off control, a name shown to senders, an executable path, and a status readout. Changes made in desktop settings preview immediately and are saved with the other settings.

- **AirPlay:** Install [UxPlay](https://github.com/FDH2/UxPlay) on the mirror computer. Its Windows build needs its documented runtime dependencies. Set the path to `uxplay.exe`, or leave it blank if `uxplay` is on `PATH`. MagicMirror runs it with video output disabled and audio sent to the default output device.
- **Google Cast (experimental):** Install [openchromecast](https://github.com/yukarikaname/openchromecast) and its `mpv` playback dependency. Set the path to `openchromecast.exe`, or leave it blank if it is on `PATH`. This emulator has verified audio casting from VLC for Android, but many stock Google apps require real Cast device credentials and will reject a PC receiver. Google's [official receiver SDKs](https://developers.google.com/cast/docs/overview) target Cast devices and Android TV.

The computer and sender must share a network that permits device discovery, and the computer firewall must allow the receiver program. These are separately installed programs; the MagicMirror build does not bundle them. If a receiver exits or cannot be found, its status appears in Remote Audio without stopping the mirror display.

## Verification

Run the focused regression suite with:

```powershell
python -m unittest discover -s tests -v
```

## Build for Windows

Double-click `Build\BuildMagicMirror.cmd` to build and open the app with the project's existing configuration. The script creates `.venv` when needed and installs the pinned application and build dependencies. Its window stays open so you can read any errors.

To build without launching:

```powershell
.\Build\build_windows.cmd
```

The packaged application is written to `dist\MagicMirror`. Use `.\Build\build_windows.cmd --run` to build and launch from a terminal. Rebuilds preserve configuration, profiles, and templates already in the output folder. Build staging stays under `.cache\pyinstaller`; personal settings are not bundled into the executable.

## Project Structure

| Path | Purpose |
| --- | --- |
| `Main.py` | Desktop application, configuration UI, layouts, and media backgrounds |
| `widget_manager.py` | Widget implementations and refresh management |
| `web_server.py` | Local web manager and remote configuration API |
| `stock_widget.py`, `sports_widget.py`, `history_widget.py` | Specialized widget modules |
| `templates/` | Reusable layout and widget templates |
| `resources/` | Application icons and screenshots |
| `tests/` | Configuration and web security regression tests |


### Version 26.10.22.5

The release number lives in `app_version.py` and appears in desktop settings, web settings, and Windows file properties.

- Calendars refresh independently. A failed feed retains its last successful data while healthy feeds continue updating. All-day dates, recurring times across daylight saving changes, cancelled occurrences, and moved events are covered by regression checks.
- In Settings → Pages, **Spread active page across readable pages** restores natural widget sizes and places crowded widgets on additional pages. Choose an active page to view them. Edit layout → Undo reverses the arrangement.
- Under a widget's Layout and visibility controls, an optional **Fixed text area** wraps long lines and shows an ellipsis when content exceeds its area. Minimum text size is applied before screen fitting; an individually oversized widget may still scale to fit the display.
- Background capture and effects use a single worker with no frame backlog. Still-image effects are cached until their settings change.
- Desktop and web General settings can restore a saved backup. Startup recovery preserves an unreadable original and loads the latest valid backup when available.


### Version 26.10.22.6

Month calendars now resize vertically and horizontally independently. In Edit layout, drag the calendar corner straight down to make it taller, or use **Calendar height** in desktop widget settings or web Layout and visibility settings. The month grid adds row space while keeping text proportions unchanged. Resizing still stops at neighboring widgets and the screen edge; hidden events are indicated with a “+ more” count.


### Version 26.10.22.7

Enable **Settings → Appearance → Hide widget outlines** to remove borders around text widgets and ticker strips. The same option is available under Style in the web manager. Changes preview immediately on the desktop; use Save changes to keep them. Selection guides remain visible while editing the layout.


### Version 26.10.22.8

Sports tickers skip selected teams with no games on the current slate. If none of the selected teams have a game, the ticker stays empty until the next update finds one. Feed failures still show an error; the normal sports view continues to explain empty schedules.

### Version 26.10.22.9

Move several widgets together: in Edit layout, Ctrl+click the widgets you want, then drag any selected widget. The selection keeps its spacing and stays within the screen without overlapping other widgets. Arrow keys move the selection, and Undo or Escape can reverse a move. Click empty space to clear the selection. Arrange selection also offers Select visible widgets and Clear selection.

The web manager supports the same grouped movement. On touch screens, use Content → Select multiple, tap the widgets, then choose Move selection and drag. Save to keep the new positions. Selections are temporary. For a saved group, give widgets the same Group name in Layout and visibility; dragging a member moves all unlocked group members on the current page. Individual resize handles still resize one widget.
