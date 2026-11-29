#!/usr/bin/env python3
"""Attended, bounded acoustic FullIO + MicArray check; never saves recording data."""

import argparse
import array
from concurrent.futures import ThreadPoolExecutor
import json
import math
import subprocess
import sys
import time

RATE = 48000
FRAMES = RATE * 4 // 5  # At most 0.8 seconds of playback.
CHANNELS = 2
CAPTURE_FRAMES = 3 * RATE
FREQUENCIES = (700, 1100)
SOURCE = 'alsa_input.platform-sound.HiFi__Mic__source'
SINK = 'alsa_output.platform-sound.HiFi__Speaker__sink'


def stimulus():
    out = array.array('h')
    half = FRAMES // 2
    for i in range(FRAMES):
        index = int(i >= half)
        pos = i % half
        envelope = min(pos, half - 1 - pos, 480) / 480
        value = round(1500 * envelope * math.sin(math.tau * FREQUENCIES[index] * pos / RATE))
        out.extend((value, 0) if index == 0 else (0, value))
    if sys.byteorder != 'little':
        out.byteswap()
    return out.tobytes()


def amplitudes(channel, frequency):
    # 0.1 s analysis windows with 0.05 s hops. Test frequencies and their
    # neighbours are integer bins. Return normalized sinusoid amplitudes.
    window = RATE // 10
    step = window // 2
    c = [math.cos(math.tau * frequency * i / RATE) for i in range(window)]
    s = [math.sin(math.tau * frequency * i / RATE) for i in range(window)]
    return [2 * math.hypot(sum(x * y for x, y in zip(channel[j:j + window], c)),
                           sum(x * y for x, y in zip(channel[j:j + window], s))) / window
            for j in range(0, len(channel) - window + 1, step)]


def qualify(samples):
    pcm = array.array('h')
    if len(samples) % (2 * CHANNELS):
        raise ValueError('capture ended on a partial frame')
    pcm.frombytes(samples)
    if sys.byteorder != 'little':
        pcm.byteswap()
    if len(pcm) < RATE * CHANNELS:
        raise ValueError('less than one second of capture')
    found = []
    for index in range(CHANNELS):
        channel = pcm[index::CHANNELS]
        candidates = []
        for tone in FREQUENCIES:
            amplitude = amplitudes(channel, tone)
            near_lo = amplitudes(channel, tone - 50)
            near_hi = amplitudes(channel, tone + 50)
            candidates.append([i for i, level in enumerate(amplitude)
                               if level >= 6 and level >= 4 * max(near_lo[i], near_hi[i], 1)])
        found.append(candidates)
    # The microphone may expose multiple channels; require the ordered pair
    # on at least one channel. No claim of microphone channel separation.
    return any(4 <= second - first <= 12 for left, right in found for first in left for second in right)


def check_capture(returncode, samples):
    # PipeWire 1.6.11 exits the recording loop when sample_limit is reached,
    # but only sets the successful exit status after a playback-style drain.
    # Require the exact frame budget, not just an exit code or nonempty data.
    expected = CAPTURE_FRAMES * CHANNELS * 2
    if returncode not in (0, 1) or len(samples) != expected:
        raise RuntimeError(f'MicArray capture incomplete: exit {returncode}, {len(samples)}/{expected} bytes')


def preflight():
    dump = subprocess.run(['pw-dump'], check=True, capture_output=True, text=True, timeout=4)
    names = {}
    running = []
    for node in json.loads(dump.stdout):
        if node.get('type') != 'PipeWire:Interface:Node':
            continue
        info = node['info']
        props = info.get('props', {})
        name = props.get('node.name')
        media = props.get('media.class') or ''
        if name:
            names[name] = media
        if info.get('state') == 'running' and media.startswith('Stream/'):
            running.append(name)
    if names.get(SOURCE) != 'Audio/Source' or names.get(SINK) != 'Audio/Sink':
        raise ValueError('the required hardware source and protected sink are not both present')
    if running != ['fullio-graph-holder']:
        raise ValueError(f'close other audio streams first (running: {running!r})')
    for unit in ('fullio-graph-holder.service', 'fullio-endpoint-keeper.service'):
        subprocess.run(['systemctl', '--user', 'is-active', '--quiet', unit], check=True, timeout=3)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--attended', action='store_true', required=True,
                   help='explicitly consent to the short in-memory MicArray capture and audible tones')
    p.parse_args()
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        p.error('run in an attended terminal')
    options = ['--raw', '--rate', str(RATE), '--channels', str(CHANNELS), '--format', 's16',
               '--properties', '{ node.dont-fallback = true node.dont-move = true }']
    try:
        preflight()
        print('Listening for two quiet tones: left, then right. No voice needed; no recording is saved.', flush=True)
        with ThreadPoolExecutor(max_workers=1) as worker:
            with subprocess.Popen(['pw-cat', '--record', *options, '--sample-count', str(CAPTURE_FRAMES),
                                   '--target', SOURCE, '-'], stdout=subprocess.PIPE) as recorder:
                capture = worker.submit(recorder.communicate, None, 6)
                try:
                    time.sleep(1)
                    subprocess.run(['pw-cat', '--playback', *options, '--target', SINK, '-'],
                                   input=stimulus(), check=True, timeout=4)
                    samples, _ = capture.result()
                    check_capture(recorder.returncode, samples)
                finally:
                    if recorder.poll() is None:
                        recorder.kill()
        if not qualify(samples):
            print('The capture did not resolve both tones in order; duplex not verified.', file=sys.stderr)
            return 1
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f'Duplex check stopped: {exc}', file=sys.stderr)
        return 1
    print('Detected both tones in order on the independent MicArray during protected playback.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
