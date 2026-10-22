"""Atomic configuration storage and validated recovery, separate from the UI."""
import json
import os
from pathlib import Path
import shutil
import tempfile
from datetime import datetime


class ConfigStore:
    def __init__(self, path, normalize):
        self.path = Path(path).resolve()
        self.backup_dir = self.path.parent / "config_backups"
        self.normalize = normalize

    def read(self, path):
        with Path(path).open(encoding="utf-8-sig") as handle:
            return self.normalize(json.load(handle))

    def list_backups(self):
        if not self.backup_dir.exists():
            return []
        return sorted((p.name for p in self.backup_dir.glob("config.*.json") if p.is_file()), reverse=True)

    def backup_path(self, name):
        if not isinstance(name, str) or Path(name).name != name or name not in self.list_backups():
            raise ValueError("Choose an available settings backup")
        path = (self.backup_dir / name).resolve()
        if path.parent != self.backup_dir.resolve():
            raise ValueError("Invalid backup location")
        return path

    def read_backup(self, name):
        return self.read(self.backup_path(name))

    def backup(self, limit=20, config=None):
        if config is None and not self.path.exists():
            return None
        # Damaged files belong in recovery copies, never the valid-backup list.
        if config is None:
            self.read(self.path)
        else:
            config = self.normalize(config)
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        name = "config." + datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".json"
        target = self.backup_dir / name
        if config is None:
            shutil.copy2(self.path, target)
        else:
            ConfigStore(target, self.normalize).save(config)
        for old in self.list_backups()[limit:]:
            self.backup_path(old).unlink()
        return str(target)

    def load(self, default):
        if not self.path.exists():
            return default, ""
        try:
            return self.read(self.path), ""
        except (OSError, ValueError, TypeError, KeyError):
            preserved = self.path.with_name("config.unreadable." + datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".json")
            try:
                shutil.copy2(self.path, preserved)
            except OSError:
                # Refuse to overwrite the only copy if preservation fails.
                raise OSError("Settings could not be read or preserved; the original file was left unchanged")
            for name in self.list_backups():
                try:
                    recovered = self.read_backup(name)
                except (OSError, ValueError, TypeError, KeyError):
                    continue
                return recovered, f"Settings recovered from {name}. The unreadable original was preserved."
            return default, "Settings could not be read. Defaults were loaded and the original file was preserved."

    def save(self, config):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.path.parent,
                                             prefix="config.", suffix=".tmp", delete=False) as handle:
                temporary = Path(handle.name)
                json.dump(config, handle, indent=4)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, self.path)
        finally:
            if temporary and temporary.exists():
                temporary.unlink()
