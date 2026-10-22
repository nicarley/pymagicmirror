"""Generate the Windows version resource from the application's release constant."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app_version import APP_VERSION


def write_version_info(path):
    parts = tuple(int(part) for part in APP_VERSION.split("."))
    if len(parts) != 4 or any(part < 0 or part > 65535 for part in parts):
        raise ValueError("The release version must contain four Windows-compatible numbers")
    content = f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={parts!r}, prodvers={parts!r}, mask=0x3f, flags=0x0,
                    OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[StringFileInfo([StringTable('040904B0', [
    StringStruct('FileDescription', 'Magic Mirror'),
    StringStruct('FileVersion', '{APP_VERSION}'),
    StringStruct('ProductName', 'Magic Mirror'),
    StringStruct('ProductVersion', '{APP_VERSION}'),
    StringStruct('OriginalFilename', 'MagicMirror.exe')
  ])]), VarFileInfo([VarStruct('Translation', [1033, 1200])])]
)
"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


if __name__ == "__main__":
    write_version_info(sys.argv[1])
