"""YouTube parsing, stream selection, cancellation, and desktop URL entry."""
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import numpy as np
from PySide6.QtTest import QTest
from media_pipeline import FramePipeline, SourceOpenError
from youtube_playback import normalize_youtube_url, preferred_stream_urls, open_youtube_source, youtube_runtime_options
import test_desktop


class YoutubeSourceTests(unittest.TestCase):
    def test_shared_mobile_shorts_and_live_urls_are_single_videos(self):
        expected = 'https://www.youtube.com/watch?v=8ssP08D2fK0'
        for url in ('  https://www.youtube.com/watch?v=8ssP08D2fK0&list=ignored  ',
                    'https://youtu.be/8ssP08D2fK0?si=share',
                    'm.youtube.com/watch?v=8ssP08D2fK0',
                    'https://youtube.com/shorts/8ssP08D2fK0',
                    'https://youtube.com/live/8ssP08D2fK0',
                    'https://www.youtube-nocookie.com/embed/8ssP08D2fK0'):
            self.assertEqual(normalize_youtube_url(url), expected)
        self.assertEqual(normalize_youtube_url('https://youtube.com/@NASA/live'), 'https://www.youtube.com/@NASA/live')
        for url in ('', 'https://youtube.com/watch?v=half', 'https://example.com/watch?v=8ssP08D2fK0', 'https://youtube.com/playlist?list=example'):
            with self.assertRaises(SourceOpenError):normalize_youtube_url(url)

    def test_stream_choice_excludes_audio_and_unsupported_protocols(self):
        info={'formats':[
            {'url':'audio','vcodec':'none','protocol':'https'},
            {'url':'drm','vcodec':'avc1','protocol':'https','has_drm':True},
            {'url':'storyboard','vcodec':'none','protocol':'mhtml'},
            {'url':'fragments','vcodec':'avc1','protocol':'http_dash_segments'},
            {'url':'1080','vcodec':'avc1','protocol':'https','height':1080},
            {'url':'720','vcodec':'avc1','protocol':'https','height':720},
            {'url':'hls','vcodec':'avc1','protocol':'m3u8_native','height':720}]}
        self.assertEqual(preferred_stream_urls(info,'720p'),['720','1080','hls'])
        self.assertEqual(preferred_stream_urls(info)[0],'1080')

    def test_packaged_runtime_works_without_system_node(self):
        with TemporaryDirectory() as directory:
            runtime=Path(directory)/'youtube-runtime'/'node.exe';runtime.parent.mkdir();runtime.touch()
            with patch.object(sys,'_MEIPASS',directory,create=True),patch('youtube_playback.shutil.which',return_value=None):
                self.assertEqual(youtube_runtime_options(),{'node':{'path':str(runtime)}})
        with patch('youtube_playback.shutil.which',return_value=None):
            with self.assertRaises(SourceOpenError):youtube_runtime_options()

    def test_stream_is_verified_and_broken_candidate_is_released(self):
        bad=Mock();bad.start.return_value=True;bad.get_frame.return_value=None
        good=Mock();good.start.return_value=True;good.get_frame.return_value=np.zeros((4,4,3),dtype=np.uint8)
        downloader=Mock();downloader.__enter__=Mock(return_value=downloader);downloader.__exit__=Mock(return_value=False)
        downloader.extract_info.return_value={'url':'test-stream','vcodec':'avc1'}
        with patch('youtube_playback.youtube_runtime_options',return_value={'node':{}}),patch('yt_dlp.YoutubeDL',return_value=downloader),patch('youtube_playback.preferred_stream_urls',return_value=['bad','good']),patch('youtube_playback.OpenCvMediaBackend',side_effect=[bad,good]):
            self.assertIs(open_youtube_source('https://youtu.be/8ssP08D2fK0','720p'),good)
        bad.stop.assert_called_once();good.stop.assert_not_called()
        self.assertEqual(good.first_frame.shape,(4,4,3))

    def test_cancelled_source_does_not_open_an_old_stream(self):
        downloader=Mock();downloader.__enter__=Mock(return_value=downloader);downloader.__exit__=Mock(return_value=False)
        downloader.extract_info.return_value={'url':'test-stream','vcodec':'avc1'}
        with patch('youtube_playback.youtube_runtime_options',return_value={'node':{}}),patch('yt_dlp.YoutubeDL',return_value=downloader),patch('youtube_playback.OpenCvMediaBackend') as backend:
            self.assertIsNone(open_youtube_source('https://youtu.be/8ssP08D2fK0','720p',lambda:False))
        backend.assert_not_called()

    def test_useful_error_reaches_ui_without_signed_stream_details(self):
        messages=[];pipeline=FramePipeline(lambda *args:None,lambda *args:messages.append(args));self.addCleanup(pipeline.close)
        def fail():raise SourceOpenError('YouTube requires sign-in for this video.')
        pipeline.open_source(fail).result(2)
        self.assertIn('requires sign-in',messages[0][2])
        def unexpected():raise RuntimeError('https://secret.example/signed-stream')
        pipeline.open_source(unexpected).result(2)
        self.assertNotIn('secret',messages[1][2])


class YoutubeDesktopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):test_desktop.DesktopRegressionTests.setUpClass.__func__(cls)
    setUp=test_desktop.DesktopRegressionTests.setUp
    settings_dialog=test_desktop.DesktopRegressionTests.settings_dialog

    def test_typing_waits_for_complete_url_and_one_pause(self):
        dialog=self.settings_dialog()
        with patch.object(self.window,'restart_camera') as restart:
            dialog.background_mode_combo.setCurrentText('YouTube');restart.reset_mock()
            dialog.background_file_input.setText('https://youtube.com/watch?v=half')
            self.assertFalse(dialog.background_load_timer.isActive());restart.assert_not_called()
            dialog.background_file_input.setText('https://www.youtube.com/watch?v=8ssP08D2fK0')
            dialog.background_file_input.setText('  https://www.youtube.com/watch?v=8ssP08D2fK0  ')
            self.assertTrue(dialog.background_load_timer.isActive());restart.assert_not_called()
            QTest.qWait(750)
            restart.assert_called_once()
            self.assertEqual(self.window.config['background_file'],'https://www.youtube.com/watch?v=8ssP08D2fK0')
            dialog.background_file_input.setText('https://youtu.be/8ssP08D2fK0')
            dialog.reject()
            self.assertFalse(dialog.background_load_timer.isActive())

    def test_invalid_link_reports_problem_without_starting_a_worker(self):
        self.window.config.update(background_mode='YouTube',background_file='not a video')
        with patch.object(self.window.frame_pipeline,'open_source') as open_source:
            self.window.setup_camera()
        open_source.assert_not_called();self.assertIn('complete YouTube',self.window.background_status)
