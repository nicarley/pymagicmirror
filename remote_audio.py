"""Manage optional LAN audio receivers used by the mirror.

The receiver protocols are implemented by separate programs.  Keeping those
programs as child processes makes their optional dependencies and failure
states visible without making the display itself depend on them.
"""

import os
from pathlib import Path
import shutil
import subprocess


RECEIVERS = {
    "airplay": {
        "program": "uxplay", "label": "AirPlay",
        "links": [
            {"label": "Download UxPlay source", "url": "https://github.com/FDH2/UxPlay/releases"},
            {"label": "UxPlay Windows setup", "url": "https://github.com/FDH2/UxPlay#building-uxplay-on-microsoft-windows-using-msys2-with-the-mingw-64-compiler"},
        ],
        "setup_note": "Windows: UxPlay needs to be built using MSYS2. Follow the Windows setup guide, then choose uxplay.exe above.",
    },
    "cast": {
        "program": "openchromecast", "label": "Google Cast (experimental)",
        "links": [
            {"label": "Download openchromecast", "url": "https://github.com/yukarikaname/openchromecast/releases"},
        ],
        "setup_note": "Windows: download and extract the Windows ZIP, then choose openchromecast.exe above. The ZIP includes the mpv player.",
    },
}


def default_remote_audio_config():
    return {
        "airplay_enabled": False,
        "airplay_name": "Magic Mirror",
        "airplay_executable": "",
        "cast_enabled": False,
        "cast_name": "Magic Mirror",
        "cast_executable": "",
    }


def normalize_remote_audio_config(value):
    defaults = default_remote_audio_config()
    if not isinstance(value, dict):
        return defaults
    for key in RECEIVERS:
        defaults[f"{key}_enabled"] = bool(value.get(f"{key}_enabled", False))
        name = str(value.get(f"{key}_name") or "Magic Mirror").strip()
        name = "".join(char for char in name if char.isprintable()).strip()
        defaults[f"{key}_name"] = name[:64] or "Magic Mirror"
        defaults[f"{key}_executable"] = str(value.get(f"{key}_executable") or "").strip()[:1024]
    return defaults


def resolve_receiver_executable(kind, requested):
    """Accept only the named receiver, never an arbitrary configured program."""
    program = RECEIVERS[kind]["program"]
    requested = requested.strip()
    if not requested:
        return shutil.which(program)
    path = Path(requested).expanduser()
    if path.name.casefold() not in {program, f"{program}.exe"}:
        return None
    if not path.is_absolute() or not path.is_file():
        return None
    return str(path)


class RemoteAudioManager:
    def __init__(self):
        self._processes = {}
        self._commands = {}
        self._states = {kind: {"state": "off", "detail": "Disabled"} for kind in RECEIVERS}

    def apply(self, value):
        settings = normalize_remote_audio_config(value)
        for kind, info in RECEIVERS.items():
            if not settings[f"{kind}_enabled"]:
                self._stop(kind)
                self._states[kind] = {"state": "off", "detail": "Disabled"}
                continue

            executable = resolve_receiver_executable(kind, settings[f"{kind}_executable"])
            if not executable:
                self._stop(kind)
                self._states[kind] = {
                    "state": "missing",
                    "detail": f"{info['program']} was not found. Set its executable path to enable this receiver.",
                }
                continue

            name = settings[f"{kind}_name"]
            command = ([executable, "-n", name, "-nh", "-vs", "0"] if kind == "airplay"
                       else [executable, "--friendly-name", name, "--no-tray"])
            process = self._processes.get(kind)
            if process is not None and process.poll() is None and self._commands.get(kind) == command:
                continue
            self._stop(kind)
            try:
                flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
                process = subprocess.Popen(
                    command,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=flags,
                )
            except OSError as exc:
                self._states[kind] = {"state": "error", "detail": f"Could not start {info['program']}: {exc}"}
                continue
            self._processes[kind] = process
            self._commands[kind] = command
            self._states[kind] = {"state": "running", "detail": f"Advertising as {name}"}

    def status(self):
        for kind, process in list(self._processes.items()):
            code = process.poll()
            if code is not None:
                self._processes.pop(kind, None)
                self._commands.pop(kind, None)
                self._states[kind] = {
                    "state": "error",
                    "detail": f"{RECEIVERS[kind]['program']} exited with code {code}. Check its installation and network access.",
                }
        return {kind: dict(state) for kind, state in self._states.items()}

    def shutdown(self):
        for kind in RECEIVERS:
            self._stop(kind)

    def _stop(self, kind):
        process = self._processes.pop(kind, None)
        self._commands.pop(kind, None)
        if process is None or process.poll() is not None:
            return
        try:
            process.terminate()
        except OSError:
            return
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            try:
                process.kill()
                process.wait(timeout=2)
            except OSError:
                pass
