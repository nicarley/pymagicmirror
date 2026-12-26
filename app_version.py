"""Single source of release identity for the app, package, and Windows build."""
# YY.MM.DD.revision: release date, then a revision starting at 1 each day.
# Keep this fixed for a release; do not derive it from the launch date.
APP_VERSION = "26.12.26.1"
RELEASE_NOTES = [
    "Polish desktop settings and the web editor with the Display Studio interface.",
    "Recognize Windows line endings during updates while preserving local code changes.",
    "Use YY.MM.DD.revision release numbers and include version information in source updates.",
    "Fix widget removal so stale settings and layout controls cannot recreate deleted widgets.",
    "Add an animated NOAA Weather Radar widget with automatic refresh, resizing, and cached playback.",
    "Fix page creation, assignments, removal, saved settings, and overnight schedules; keep web page previews consistent.",
    "Reload and refresh all widgets when finishing layout editing with Done or the E shortcut.",
    "Repair YouTube playback with bundled runtime support, smoother URL entry, and clear loading and error feedback.",
    "Create a settings backup in a chosen file, or restore a selected backup from desktop and web settings.",
    "Widgets can sit closer together with a 6-pixel gap; Remote Audio includes official receiver download and Windows setup links.",
    "Select several widgets and drag them together while preserving their spacing, with undo and overlap protection.",
    "Sports tickers skip selected teams with no games on the current slate.",
    "Hide widget outlines with a checkbox in Appearance settings.",
    "Resize month calendars taller or wider independently, with normal text proportions and height controls in desktop and web settings.",
    "Calendars refresh independently, preserve all-day dates, and handle recurring times across daylight saving changes.",
    "Spread crowded widgets across pages; wrap text inside optional fixed areas.",
    "Background frame processing runs outside the interface, with cached image effects.",
    "Restore saved settings from desktop or web; recover a valid backup if startup settings are damaged.",
    "Version information is shared by the desktop app, web manager, and Windows executable.",
]
