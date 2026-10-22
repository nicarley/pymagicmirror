"""Receiver setup and process lifecycle checks without opening LAN ports."""

import unittest
from unittest.mock import patch

from remote_audio import RemoteAudioManager, normalize_remote_audio_config, resolve_receiver_executable


class FakeProcess:
    def __init__(self):
        self.code = None
        self.terminated = False

    def poll(self):
        return self.code

    def terminate(self):
        self.terminated = True
        self.code = 0

    def wait(self, timeout=None):
        return self.code

    def kill(self):
        self.code = -9


class RemoteAudioTests(unittest.TestCase):
    def test_normalization_defaults_off_and_cleans_names(self):
        config = normalize_remote_audio_config({"airplay_enabled": True, "airplay_name": "  Kitchen\n "})
        self.assertTrue(config["airplay_enabled"])
        self.assertEqual(config["airplay_name"], "Kitchen")
        self.assertFalse(config["cast_enabled"])

    def test_explicit_path_must_name_the_expected_receiver(self):
        with patch("remote_audio.Path.is_file", return_value=True):
            self.assertIsNone(resolve_receiver_executable("airplay", "C:/tools/cmd.exe"))

    def test_start_reuse_stop_and_report_exit(self):
        manager = RemoteAudioManager()
        first = FakeProcess()
        second = FakeProcess()
        settings = {"airplay_enabled": True, "airplay_name": "Kitchen"}
        with patch("remote_audio.resolve_receiver_executable", return_value="uxplay.exe"), \
             patch("remote_audio.subprocess.Popen", side_effect=[first, second]) as popen:
            manager.apply(settings)
            self.assertEqual(popen.call_args.args[0],
                             ["uxplay.exe", "-n", "Kitchen", "-nh", "-vs", "0"])
            self.assertEqual(manager.status()["airplay"]["state"], "running")
            manager.apply(settings)
            self.assertEqual(popen.call_count, 1)
            first.code = 1
            self.assertEqual(manager.status()["airplay"]["state"], "error")
            manager.apply(settings)
            self.assertEqual(popen.call_count, 2)
            manager.apply({})
            self.assertTrue(second.terminated)
            self.assertEqual(manager.status()["airplay"]["state"], "off")


if __name__ == "__main__":
    unittest.main()
