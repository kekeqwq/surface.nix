#!/usr/bin/env python3
"""Offline checks for the bounded duplex stimulus and acoustic detector."""

import array
from pathlib import Path
import runpy
import sys
import unittest

M = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'scripts/denali-fullio-duplex-check.py'))
RATE, FRAMES = M['RATE'], M['FRAMES']


def stereo_bytes(values):
    pcm = array.array('h', values)
    if sys.byteorder != 'little':
        pcm.byteswap()
    return pcm.tobytes()


def sample_chunks(include_left=True, include_right=True, reverse=False):
    pcm = array.array('h')
    pcm.frombytes(M['stimulus']())
    if sys.byteorder != 'little':
        pcm.byteswap()
    half = FRAMES // 2
    first = [pcm[2 * i] // 10 if include_left else 0 for i in range(half)]
    second = [pcm[2 * (half + i) + 1] // 10 if include_right else 0 for i in range(half)]
    samples = [0] * (RATE // 3) + (second + first if reverse else first + second) + [0] * (RATE // 3)
    return stereo_bytes(s for sample in samples for s in (0, sample))


class Duplex(unittest.TestCase):
    def test_stimulus_bounded_and_alternating_channels(self):
        raw = M['stimulus']()
        pcm = array.array('h')
        pcm.frombytes(raw)
        if sys.byteorder != 'little':
            pcm.byteswap()
        self.assertEqual(len(raw), FRAMES * 4)
        self.assertLess(FRAMES, RATE)
        self.assertLessEqual(max(map(abs, pcm)), 1500)
        self.assertFalse(any(pcm[1:FRAMES:2]))
        self.assertFalse(any(pcm[FRAMES::2]))

    def test_resolves_attenuated_delayed_pair(self):
        self.assertTrue(M['qualify'](sample_chunks()))

    def test_rejects_silence_one_tone_and_reversed_order(self):
        for sample in (sample_chunks(False, False), sample_chunks(True, False),
                       sample_chunks(False, True), sample_chunks(reverse=True)):
            self.assertFalse(M['qualify'](sample))

    def test_pipewire_sample_limit_exit_requires_every_frame(self):
        blob = bytes(M['CAPTURE_FRAMES'] * M['CHANNELS'] * 2)
        for status in (0, 1):
            M['check_capture'](status, blob)
            with self.assertRaises(RuntimeError):
                M['check_capture'](status, blob[:-4])
        with self.assertRaises(RuntimeError):
            M['check_capture'](-9, blob)
        with self.assertRaises(RuntimeError):
            M['check_capture'](1, blob + b'\0' * 4)

    def test_rejects_truncated_capture(self):
        for sample in (b'\0', b'\0' * 400):
            with self.assertRaises(ValueError):
                M['qualify'](sample)


if __name__ == '__main__':
    unittest.main()
