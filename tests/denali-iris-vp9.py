"""No media devices, decoders, Nix store or large buffers needed."""
import hashlib
import io
import runpy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

api = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'scripts/denali-iris-vp9.py'))
frame_hashes = api['frame_hashes']
HEADER = b'YUV4MPEG2 W4 H4 F30:1 Ip A1:1 C420jpeg\n'
FRAMES = [b'FRAME\n' + bytes([i]) * 24 for i in range(3)]


class DecoderEvidence(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(frame_hashes.__globals__, WIDTH=4, HEIGHT=4, FRAMES=3))

    def test_frames_are_compared_in_order(self):
        expected = [hashlib.sha256(f[6:]).digest() for f in FRAMES]
        for header in (HEADER, HEADER.replace(b'C420jpeg', b'C420')):
            self.assertEqual(frame_hashes(io.BytesIO(header + b''.join(FRAMES))), expected)
            self.assertNotEqual(frame_hashes(io.BytesIO(header + b''.join(reversed(FRAMES)))), expected)

    def test_missing_truncated_repeated_extra_or_wrong_format(self):
        full = HEADER + b''.join(FRAMES)
        for bad in (full[:-1], full + b'junk', full + FRAMES[0], full.replace(b'W4', b'W8'),
                    full.replace(b'C420jpeg', b'C420p10'), full.replace(FRAMES[1], FRAMES[0]),
                    full.replace(b'FRAME\n', b'OTHER\n')):
            with self.assertRaises(ValueError):
                frame_hashes(io.BytesIO(bad))

    def test_gstreamer_no_software_fallback_and_no_device_probe_in_control(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict('os.environ', DENALI_GST_PLUGINS=temp,
                                                               GST_PLUGIN_PATH_1_0='/unrelated'):
            root = Path(temp)
            for name in ('coreelements', 'matroska', 'videoconvertscale', 'y4m', 'vpx', 'video4linux2'):
                (root / f'libgst{name}.so').touch()
            for hardware in (True, False):
                work = root / str(hardware)
                work.mkdir()
                env = api['gst_environment'](work, hardware)
                self.assertNotIn('GST_PLUGIN_PATH_1_0', env)
                path = Path(env['GST_PLUGIN_SYSTEM_PATH_1_0'])
                self.assertEqual((path / 'libgstvideo4linux2.so').exists(), hardware)
                self.assertEqual((path / 'libgstvpx.so').exists(), not hardware)

    def test_missing_device_prevents_encoding_or_fallback(self):
        with patch.dict(api['run'].__globals__, iris_device=Mock(side_effect=ValueError('unbound'))), \
                patch('subprocess.run') as proc:
            for mode in ('iris-gst', 'iris-ffmpeg'):
                with self.assertRaisesRegex(ValueError, 'unbound'):
                    api['run'](Path.cwd(), mode)
        proc.assert_not_called()

    def test_software_does_not_open_iris_and_reports_mismatch(self):
        decode = Mock(side_effect=[([b'a', b'b', b'c'], 2), ([b'b', b'a', b'c'], 1)])
        device = Mock(side_effect=AssertionError('touched Iris'))
        with patch.dict(api['run'].__globals__, decode=decode, iris_device=device), patch('subprocess.run'):
            report = api['run'](Path.cwd(), 'software')
        self.assertEqual([call.args[1] for call in decode.call_args_list], ['vp9', 'vp9dec'])
        self.assertEqual(report['mismatch_indices'], [0, 1])
        self.assertNotIn('runtime_after_close', report)


if __name__ == '__main__':
    unittest.main()
