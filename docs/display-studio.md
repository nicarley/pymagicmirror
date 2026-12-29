# Display Studio and Liquid Glass

Liquid Glass adds a large blue clock, a centered date and translucent panels to the mirror. Display Studio provides the desktop settings window and browser editor. Installing this source update leaves your saved configuration in place.

## Choose the display

- **Keep your layout.** In desktop Settings, open **Appearance → Theme Preset** and choose **Liquid Glass**. The theme applies across pages and keeps your widget positions.
- **Use the starter layout.** In **Settings → Pages → Layout Templates**, choose **Liquid Glass** and select **Apply Template**. In the browser editor, use **Widgets → Templates**. Applying the template also selects the theme. If your current page already contains widgets, the template opens a separate page and preserves your original layout. You can switch back under **Pages**.
- **Set up a new mirror.** Choose **Liquid Glass** for both the theme and starter template during setup. The starter adapts to portrait and landscape screens. After you manually arrange the widgets, the mirror keeps your edited positions and sizes.

The starter displays an agenda when a calendar feed is configured and a local month calendar otherwise. It includes a headline panel when an RSS feed is available. Check the weather location and sunrise coordinates in **Widgets**.

## Interface changes

- A muted green accent, consistent surfaces, spacing and typography in light and dark mode.
- A navigation sidebar in desktop Settings, with the existing tabs retained for smaller windows and large system fonts.
- A browser workspace with navigation, a central display preview and a settings panel.
- Separate Preview and Edit layout modes. Preview hides selection boxes. Editing retains drag, resize, keyboard movement, alignment and undo.
- A page selector beside the preview, with a clear message when a page change has not been saved.
- Templates, alignment tools and widget actions in expandable sections. Widget labels use their friendly names.
- An optional Studio display preset with softened colors, sharp text and hidden widget outlines. Existing configurations are not automatically restyled or rearranged.

## Install into an existing Windows checkout

The installer supports the original checkout at `1acea35` and the Display Studio release `26.12.26.1` at `a240ebd`. Close MagicMirror and extract the updated project into a separate folder. Open PowerShell in the extracted folder and set `-Target` to the existing project directory.

```powershell
.\tools\Install-DisplayStudio.ps1 -Target 'D:\projects\MagicMirror'
```

Before copying, the installer checks all eleven files and backs up the existing copies in a uniquely named `studio-backup-*` directory inside the target. It updates these files only.

| Purpose | Files |
| --- | --- |
| Display and editors | `Main.py`, `web_server.py`, `interface_theme.py` |
| Glass drawing | `liquid_glass.py`, `glass_weather.py`, `glass_sky.py` |
| Widgets and layout | `widget_manager.py`, `widget_layout.py`, `weather_radar.py` |
| Version and packaging | `app_version.py`, `pyproject.toml` |

The installer leaves settings, templates and media untouched. If a copy fails, it attempts to restore the previous files and remove newly added modules. Restart MagicMirror from the destination folder using your usual Python launch command. The source update includes the version from `app_version.py`. If you run a packaged Windows executable, [rebuild the executable](../README.md#build-for-windows) to include the new code and version.

If PowerShell blocks script execution, verify the download and run the following commands from the extracted update folder. This unblocks only the installer file and uses a separate PowerShell process. Organization Group Policy still applies.

```powershell
Unblock-File -LiteralPath '.\tools\Install-DisplayStudio.ps1'
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File '.\tools\Install-DisplayStudio.ps1' -Target 'D:\projects\MagicMirror'
```

The installer compares UTF-8 source against the supported GitHub files and the update, treating Windows CRLF and Unix LF line endings as equivalent. Other whitespace and code changes count as local edits. If all eleven files already match the update, the installer leaves them untouched and skips the backup.

If the installer reports that a file contains other changes, it stops before replacing any files. Compare the local edits with the update and merge any changes you want to retain. Keep the updated modules together so the app can load its drawing and layout code.

To return to the prior source version, close the application and copy the files from the matching `studio-backup-*` directory over the corresponding project files. New modules that have no backup copy can remain unused. The backup covers source files only. Use MagicMirror’s settings backup feature if you also want to restore an earlier configuration.

## Design references

- [Home Assistant’s dashboard design](https://www.home-assistant.io/blog/2024/03/04/dashboard-chapter-1/) informed the alignment and grouping of controls.
- [DAKboard](https://dakboard.com/site) illustrates how to make time, calendar and weather information easy to read.
- [MagicMirror community examples](https://forum.magicmirror.builders/category/12/show-your-mirror) show how to keep the display useful as a mirror.
