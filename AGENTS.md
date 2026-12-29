# MagicMirror versioning

For every MagicMirror app update, bump `APP_VERSION` in `app_version.py` in the same change, including fixes and visual changes.

- Check the current version and published tags. Use `YY.MM.DD.revision` with the local release date. Start at 1 each day and increment for every subsequent update that day. Never reuse a version.
- Update `RELEASE_NOTES` and the current release and history in `README.md`. The Windows release workflow publishes the first three notes.
- Keep the version fixed across launches and rebuilds of the same update. Verify that the desktop app, web manager and any rebuilt Windows executable report the same version.
