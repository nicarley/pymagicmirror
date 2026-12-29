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

## Liquid Glass

New setups start with **Liquid Glass** selected. On an existing mirror, open **Settings → Pages → Layout Templates**, choose **Liquid Glass**, then select **Apply Template** and **Save changes**. If your current page already has widgets, the template opens a separate page. Use **Pages → Active Page** to switch back.

The template centers a 24-hour clock above the calendar and forecast. It uses configured calendar feeds for the agenda and shows a local month when no feeds are available. A configured RSS feed adds a headline below the system gauges and daylight times. Use **Widgets** to change the time format, weather location or individual sources.

The layout adapts to portrait and landscape displays until you move or resize widgets. Those edits save the arrangement you chose. The theme applies across pages. To change the styling alone, use **Appearance → Theme Preset** in the desktop app or web manager. Choose **Default** to return to the classic appearance.

## Release versions

The current release is **26.12.29.1**. Every app update gets a new `YY.MM.DD.revision` number. The first update each day uses revision `1`. Each further update that day increments the revision by one.

`app_version.py` is the single source for the desktop app, web manager, Python package and Windows build. Keep the version fixed for each release, rather than changing it when the app starts. Source updates include this file; packaged Windows executables need to be rebuilt to receive a new version.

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
  - saved widget areas preserve the page arrangement across reloads and screen sizes; content scales to fit
  - automatic spacing resolves overlap when adding or deliberately resizing widgets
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
- `weatherradar` (animated NOAA national or St. Louis/KLSX radar)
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
- `weatherforecast`
- `weatherradar` (animated NOAA radar), `sunrisesunset`, and `astronomy` rely on network lookups.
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
- **Google Cast (experimental):** Download [openchromecast](https://github.com/yukarikaname/openchromecast/releases). Its Windows ZIP includes the `mpv` playback dependency. Set the path to `openchromecast.exe`, or leave it blank if it is on `PATH`. This emulator has verified audio casting from VLC for Android, but many stock Google apps require real Cast device credentials and will reject a PC receiver. Google's [official receiver SDKs](https://developers.google.com/cast/docs/overview) target Cast devices and Android TV.

The computer and sender must share a network that permits device discovery, and the computer firewall must allow the receiver program. These are separately installed programs; the MagicMirror build does not bundle them. If a receiver exits or cannot be found, its status appears in Remote Audio without stopping the mirror display.

## Verification

Run the focused regression suite with:

```powershell
python -m unittest discover -s tests -v
```

## Build for Windows

Download the portable Windows x64 ZIP from [GitHub Releases](https://github.com/nicarley/pymagicmirror/releases). Extract the entire folder and run `MagicMirror.exe`. See [Windows release instructions](docs/windows-release.md) for upgrading an existing installation.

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
| `liquid_glass.py`, `glass_weather.py`, `glass_sky.py` | Mirror panels, clock, weather and sky illustrations |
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

### Version 26.10.22.10

Reduced the minimum gap between widgets from 12 to 6 display pixels, including automatic arrangement, dragging, grouped moves, resizing, and web controls. Overlap protection remains enabled.

Remote Audio now includes official UxPlay source downloads, UxPlay Windows setup instructions, and openchromecast downloads in both desktop settings and the web manager. UxPlay requires its documented Windows build/setup steps; the openchromecast Windows ZIP includes mpv. Download and install the receiver on the mirror computer, then select its executable in Remote Audio.


### Version 26.10.22.11

In **Settings → General → Backup and restore**, **Create backup…** lets you choose a file name and location for your current settings. **Restore backup…** opens a file chooser and validates the selected JSON file before asking to restore it. The automatic backup list is still available. Restoring first preserves the current settings, including live edits, in an automatic backup.

The web manager has the same controls under Display. Supported browsers on localhost or HTTPS offer a save-file chooser; other browsers use their normal download location or save prompt. Restore opens a file chooser on the device running the browser. Backups include widget layouts, calendar links, and credentials; they reference media files by path and do not copy media, profiles, or templates.


### Version 26.10.22.12

YouTube backgrounds use the updated playback library and its required JavaScript support. The Windows build bundles the runtime and solver scripts. Source users need Node.js 22 or newer (or a supported Deno runtime) available on PATH; Windows builds require Node.js 22 or newer to stage the bundled runtime. See the [yt-dlp setup guide](https://github.com/yt-dlp/yt-dlp/wiki/EJS).

Choose **YouTube** as the background mode, paste a video or live-stream URL, and wait for playback. Desktop URL entry waits until typing pauses; **Load / retry video** retries immediately, and the status reports loading, playing, or a useful error. The web manager starts playback when you save changes and has a **Check playback** button. Shared, mobile, Shorts, and live-video links are accepted. Public videos are supported; videos requiring sign-in cannot play through this background player. This fixes video playback; YouTube background audio remains unsupported by the existing OpenCV backend.


### Version 26.10.22.13

Finishing layout editing with **Done** or the **E** shortcut reloads all widgets using the edited settings and starts a fresh update, including widgets on other pages. Existing cached content stays visible while feeds refresh. Background video playback continues. Saving layout changes in the web manager already reloads the widgets.


### Version 26.10.22.14

Page changes stay connected to the settings dialog after saving. New widgets and built-in templates use the active page. Removing a page moves its widgets to default and pauses schedules that targeted it; an old widget editor can no longer restore a removed page or undo a group move. Page choices refresh after adding a page, and page names are created explicitly with Add Page instead of while typing into a selector. Discard restores the original pages and assignments.

Scene schedules and widget visibility use the application's timezone. An overnight Friday rule continues into Saturday morning, and the end time is exclusive so adjacent scenes switch at the boundary. Equal start and end times mean all day. Missing pages are skipped instead of being recreated by the scheduler, and deleting the last schedule leaves an empty schedule.

In the web manager, switching to a different page hides the old page image and explains that Save changes will switch the display. Widgets assigned to the active page appear in the draft layout immediately. Built-in templates add widgets to the active page; saved templates restore layouts across all pages, as explained in the desktop template section.

### Version 26.10.22.15

- Add **Weather Radar** from the Weather category to show the [NOAA CONUS radar GIF](https://radar.weather.gov/ridge/standard/CONUS_loop.gif) as a looping animation.
- Radar refreshes every five minutes by default. Adjust refresh frequency and image width in widget settings, or move and resize it in Edit Layout.
- Downloads run in the background. A failed refresh keeps the last successful animation visible with a saved-radar notice; finishing layout editing reloads playback safely.

### Version 26.10.22.16

- Fix removing widgets from desktop settings: the old editor no longer recreates deleted widgets when the list refreshes or settings are saved.
- Keep the next widget selected after removal and clear the editor when the last widget is removed.
- Ignore stale layout/status lookups and cancel active layout gestures when removing a widget, including through the web manager.

### Version 26.11.12.1

- In Weather Radar settings, choose **National radar (CONUS)** or **St. Louis radar (KLSX)**. Both desktop settings and the web manager save the selection. Existing radar widgets keep the national feed until changed. Switching sources clears the previous source's animation, including pending downloads.
- Saved layouts now retain each widget's screen area across reloads, page switches, content refreshes, and different window sizes. Text and images scale proportionally within those areas; calendars continue to fit their grids and tickers keep their full-width strips.
- For an existing layout, finish Edit layout with **Done**, or save settings once, to retain its displayed areas. Dragging, resizing, and layout controls still allow deliberate changes.

### Version 26.12.26.1

- Introduce the Display Studio desktop settings and web editor, with an optional Studio appearance preset.
- Accept Windows CRLF line endings during source updates while continuing to protect local code changes.
- Use `YY.MM.DD.revision` release numbers and update the shared version file alongside the interface files.

### Version 26.12.29.1

- Add the Liquid Glass theme, a responsive mirror layout and illustrated weather, daylight and moon widgets.
- Preserve manually arranged widget positions across refreshes, page changes and different display sizes.
- Respect text size settings in Liquid Glass month calendars and show extra event counts beside each date.
