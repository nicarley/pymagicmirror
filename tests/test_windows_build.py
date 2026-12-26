"""Checks for the runtime files required by the Windows release builder."""
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from Build.prepare_youtube_runtime import prepare_runtime


class WindowsRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.node = self.root / "node.exe"
        self.node.write_bytes(b"node-runtime-fixture")
        self.license = self.root / "LICENSE"
        self.license.write_text("Node.js license fixture", encoding="utf-8")
        self.target = self.root / "staged"

    def version(self, text):
        return patch("Build.prepare_youtube_runtime.subprocess.run",
                     return_value=subprocess.CompletedProcess([], 0, text, ""))

    def test_stages_runtime_and_license_without_changing_sources(self):
        with self.version("v22.22.0\n"):
            self.assertEqual(prepare_runtime(self.node, self.target), self.target)
        self.assertEqual((self.target / "node.exe").read_bytes(), self.node.read_bytes())
        self.assertEqual((self.target / "LICENSE.txt").read_bytes(), self.license.read_bytes())

    def test_accepts_license_txt_from_windows_installations(self):
        self.license.rename(self.root / "LICENSE.txt")
        with self.version("v24.1.0\n"):
            prepare_runtime(self.node, self.target)
        self.assertTrue((self.target / "LICENSE.txt").is_file())

    def test_rejects_missing_runtime_before_staging(self):
        with self.assertRaisesRegex(RuntimeError, "Install Node.js"):
            prepare_runtime(self.root / "missing.exe", self.target)
        self.assertFalse(self.target.exists())

    def test_rejects_old_or_unrecognized_runtime(self):
        for version in ("v20.19.0\n", "unexpected output"):
            with self.subTest(version=version), self.version(version):
                with self.assertRaisesRegex(RuntimeError, "22 or newer"):
                    prepare_runtime(self.node, self.target)
        self.assertFalse(self.target.exists())

    def test_requires_license_before_staging(self):
        self.license.unlink()
        with self.version("v22.22.0\n"):
            with self.assertRaisesRegex(RuntimeError, "LICENSE is missing"):
                prepare_runtime(self.node, self.target)
        self.assertFalse(self.target.exists())


if __name__ == "__main__":
    unittest.main()
