"""Stage the installed Node.js runtime and its license for the Windows bundle."""
from pathlib import Path
import re
import shutil
import subprocess
import sys


def prepare_runtime(node_path=None, destination=None):
    node_path = node_path or shutil.which("node")
    if not node_path or not Path(node_path).is_file():
        raise RuntimeError("Install Node.js 22 or newer and make node available on PATH before building.")
    node = Path(node_path).resolve()
    result = subprocess.run([str(node), "--version"], check=True, capture_output=True,
                            text=True, timeout=15)
    version = re.fullmatch(r"v(\d+)\.\d+\.\d+", result.stdout.strip())
    if not version or int(version.group(1)) < 22:
        raise RuntimeError("The Windows build requires Node.js 22 or newer.")
    license_path = next((node.parent / name for name in ("LICENSE", "LICENSE.txt")
                         if (node.parent / name).is_file()), None)
    if license_path is None:
        raise RuntimeError("Node.js LICENSE is missing beside node.exe. Use the official Node.js distribution.")
    destination = Path(destination) if destination is not None else (
        Path(__file__).resolve().parents[1] / ".cache" / "pyinstaller" / "youtube-runtime")
    destination.mkdir(parents=True, exist_ok=True)
    shutil.copy2(node, destination / "node.exe")
    shutil.copy2(license_path, destination / "LICENSE.txt")
    return destination


if __name__ == "__main__":
    if sys.platform != "win32":
        raise SystemExit("Build the Windows executable on Windows.")
    print(f"YouTube runtime staged in {prepare_runtime()}")
