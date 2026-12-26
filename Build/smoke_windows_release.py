"""Launch the packaged app with isolated settings and check its web manager."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from urllib.error import URLError
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app_version import APP_VERSION


def smoke_test(executable):
    executable = Path(executable).resolve()
    if not executable.is_file():
        raise RuntimeError(f"Missing Windows executable: {executable}")
    runtime = executable.parent / "_internal" / "youtube-runtime"
    if not (runtime / "LICENSE.txt").is_file():
        raise RuntimeError("Packaged Node.js license is missing")
    subprocess.run([str(runtime / "node.exe"), "--version"], check=True, timeout=15)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    with TemporaryDirectory(prefix="magicmirror-smoke-") as directory:
        config = {
            "background_mode": "None", "fullscreen": False,
            "onboarding_completed": True, "widget_positions": {}, "widget_settings": {},
            "web_server_enabled": True, "web_server_host": "127.0.0.1",
            "web_server_port": port, "auto_relaunch_on_crash": False,
        }
        Path(directory, "config.json").write_text(json.dumps(config), encoding="utf-8")
        environment = dict(os.environ, QT_QPA_PLATFORM="offscreen")
        process = subprocess.Popen([str(executable)], cwd=directory, env=environment)
        try:
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    raise RuntimeError(f"Packaged app exited during startup: {process.returncode}")
                try:
                    with urlopen(f"http://127.0.0.1:{port}/api/state", timeout=3) as response:
                        state = json.load(response)
                except (URLError, TimeoutError):
                    time.sleep(0.5)
                    continue
                if state["meta"]["version"] != APP_VERSION:
                    raise RuntimeError("Packaged app reports the wrong release version")
                with urlopen(f"http://127.0.0.1:{port}/", timeout=3) as response:
                    html = response.read().decode("utf-8")
                if "__STUDIO_CSS__" in html or "Display Studio" not in html:
                    raise RuntimeError("Packaged Display Studio interface is incomplete")
                print(f"Packaged Windows app and web manager report {APP_VERSION}")
                return
            raise RuntimeError("Packaged app did not start its web manager within 60 seconds")
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=10)


if __name__ == "__main__":
    smoke_test(sys.argv[1])
