# MagicMirror for Windows

This is the portable Windows x64 build. Python and Node.js are bundled; no separate installation of either is needed.

1. Download the Windows x64 ZIP from the GitHub release.
2. Extract the entire ZIP into a writable folder. Keep `MagicMirror.exe` beside the `_internal` folder.
3. Open `MagicMirror.exe` from the extracted `MagicMirror` folder.

To keep an existing setup, close MagicMirror, back up its folder, and copy your `config.json`, `profiles`, `templates` and any local media into the new application folder. Keep any media paths referenced by your settings valid. Release packages contain no personal settings or saved templates.

The executable is unsigned. A SHA-256 checksum is supplied beside the ZIP so you can verify the download. Check the version in desktop Settings → Diagnostics or in the web manager.

Windows releases are built and tested by the `Windows release` GitHub Actions workflow. It uses the version in `app_version.py`, validates the packaged application's startup and web manager, and publishes the ZIP and checksum only after those checks pass. Published versions are never replaced; increase the revision before publishing another build.
