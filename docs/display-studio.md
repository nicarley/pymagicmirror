# Display Studio

This update reorganizes the native settings window and browser editor around a quieter visual hierarchy. It is built on `master` at `1acea35ab794f423cad3ffca1d6d46ebdad67a83`.

## Interface changes

- A muted green accent, consistent surfaces, spacing and typography in light and dark mode.
- A navigation sidebar in desktop Settings, with the existing tabs retained for smaller windows and large system fonts.
- A browser workspace with navigation, a central display preview and a settings panel.
- Separate Preview and Edit layout modes. Preview hides selection boxes; editing retains drag, resize, keyboard movement, alignment and undo.
- A page selector beside the preview, with a clear message when a page change has not been saved.
- Templates, alignment tools and widget actions in expandable sections. Widget labels use their friendly names.
- An optional Studio display preset with softened colors, sharp text and hidden widget outlines. Existing configurations are not automatically restyled or rearranged.

The new presentation does not change widget positioning, feed handling, radar sources, configuration storage or deployment settings. Any earlier local radar/layout work that was not pushed to GitHub must be merged separately. The installer refuses to replace source files containing other changes.

## Install into an existing Windows checkout

Close MagicMirror, download and extract the Display Studio update archive, then open PowerShell in the extracted folder:

```powershell
.\tools\Install-DisplayStudio.ps1 -Target 'D:\projects\MagicMirror'
```

The installer checks the existing source before making changes, creates a uniquely named `studio-backup-*` directory, and updates only `Main.py`, `web_server.py`, `interface_theme.py` and `app_version.py`. It leaves configuration, templates and media in place. It restores the previous files if a copy fails. Restart MagicMirror from the destination folder using your normal launch method. This is a source update, not a rebuilt Windows executable.

If PowerShell blocks script execution, run the following from the extracted update folder. This unblocks only the installer file and uses a separate PowerShell process; it does not change saved execution-policy settings. Organization Group Policy still applies.

```powershell
Unblock-File -LiteralPath '.\tools\Install-DisplayStudio.ps1'
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File '.\tools\Install-DisplayStudio.ps1' -Target 'D:\projects\MagicMirror'
```

The installer compares UTF-8 source against the original GitHub files and the update, treating Windows CRLF and Unix LF line endings as equivalent. It preserves all other whitespace and code differences when checking for local changes. If all four files already match the update, it reports that Display Studio is already installed and leaves them untouched.

Download a fresh update archive when installing a new release so the installer and version file come from the same release. Version numbers use `YY.MM.DD.revision`; `26.12.26.1` is the first release on December 26, 2026. Check the installed number in desktop Settings → Diagnostics or in the web manager after restarting. Rebuild a packaged Windows executable to update its embedded version.

Earlier installers used incorrect baseline checksums or treated Windows line endings as local edits. If an older installer rejects an unchanged download, download a fresh archive before retrying. A remaining "contains other changes" message should be investigated rather than bypassed.

To return to the prior version, close the application and copy the backed-up source files over the corresponding files in the project. If `interface_theme.py` did not previously exist, it can remain unused after restoring the original source files.

## Design references

- [Home Assistant: dashboard design and Sections](https://www.home-assistant.io/blog/2024/03/04/dashboard-chapter-1/): consistent alignment, grouped controls and preserving spatial memory.
- [DAKboard](https://dakboard.com/site): legible time, calendar and weather information with a clear hierarchy.
- [MagicMirror community examples](https://forum.magicmirror.builders/category/12/show-your-mirror): restrained mirror displays and glanceable information.

These inform the layout direction; this update does not copy their code or assets.

## Validation and remaining checks

The embedded browser JavaScript passes 26 behavioral checks, including existing drag, resize, collision, undo, save and calendar checks plus new preview-mode, page-picker and disclosure checks. Python compilation and whitespace checks also pass.

Native PySide6 execution, the Windows installer, and visual checks at different browser sizes remain to be run on a connected machine. PySide6 and PowerShell are not installed in the editing environment. The cloud browser could not reach the local preview server. Before treating this draft as a release, check the native navigation at normal and enlarged text sizes, browser layouts at desktop and phone widths, dark mode, and a save/reload with an existing configuration.
