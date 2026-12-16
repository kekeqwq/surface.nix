"""Compare 120 ordered VP9 frames against a forced software reference, never auto-decode.

The software test excludes V4L2 from the GStreamer registry. The two Iris
modes open the device and require the experimental DT and service after boot.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

WIDTH, HEIGHT, FRAMES = 1280, 720, 120
NODE = Path('/sys/firmware/devicetree/base/soc@0/video-codec@aa00000')
FFMPEG = ['ffmpeg', '-hide_banner', '-nostdin', '-loglevel', 'error', '-xerror']


def iris_device():
    if (os.geteuid() == 0 or not os.uname().release.endswith('-Surface')
            or not Path('/run/current-system').samefile('/run/booted-system')):
        raise ValueError('requires an unprivileged user on the booted Denali daily system')
    if ((NODE / 'status').read_bytes() != b'okay\0'
            or (NODE / 'firmware-name').read_bytes() != b'qcom/x1e80100/microsoft/Denali/qcvss8380.mbn\0'):
        raise ValueError('not running the selected Iris DT')
    subprocess.run(['systemctl', 'is-active', '--quiet', 'denali-iris.service'], check=True, timeout=5)
    devices = sorted(Path('/sys/class/video4linux').glob('video*'))
    names = [(dev / 'name').read_text().strip() for dev in devices]
    if sorted(names) != ['qcom-iris-decoder', 'qcom-iris-encoder']:
        raise ValueError('first test requires just the two Iris endpoints; no unrelated V4L2 devices')
    for dev in devices:
        if (not (dev / 'device/of_node').samefile(NODE)
                or (dev / 'device/driver').resolve(strict=True).name != 'qcom-iris'
                or not os.access(Path('/dev') / dev.name, os.R_OK | os.W_OK)):
            raise ValueError(f'wrong driver, device or access for {dev.name}')
    return (devices[names.index('qcom-iris-decoder')] / 'device').resolve(strict=True)


def gst_environment(work, hardware):
    # Ignore desktop plugin paths and stale cached V4L2 probe results. Do not
    # scan camera devices merely to run the software/format control.
    env = {k: v for k, v in os.environ.items() if not k.startswith('GST_')}
    plugin_dir = work / 'plugins'
    plugin_dir.mkdir()
    search = [Path(p) for p in env.get('DENALI_GST_PLUGINS', '').split(':') if p]
    plugins = ['coreelements', 'matroska', 'videoconvertscale', 'y4m', 'video4linux2' if hardware else 'vpx']
    for name in plugins:
        found = [p / f'libgst{name}.{ext}' for p in search for ext in ('so', 'dylib')
                 if (p / f'libgst{name}.{ext}').is_file()]
        if len(found) != 1:
            raise ValueError(f'need exactly one {name} plugin; use the pinned denali-iris shell')
        (plugin_dir / found[0].name).symlink_to(found[0])
    env.update(NIX_PROFILES='', GST_PLUGIN_SYSTEM_PATH_1_0=str(plugin_dir),
               GST_REGISTRY_1_0=str(work / 'registry.bin'))
    return env


def frame_hashes(stream):
    # Y4M normalizes row padding/strides. Compare visible 8-bit 4:2:0 bytes,
    # not buffers, container metadata, frame counts alone or display output.
    header = stream.readline(1024)
    fields = header.split()
    if (not header.startswith(b'YUV4MPEG2 ') or not header.endswith(b'\n')
            or f'W{WIDTH}'.encode() not in fields or f'H{HEIGHT}'.encode() not in fields
            or not any(re.fullmatch(rb'C420(?:jpeg|mpeg2|paldv)?', field) for field in fields)):
        raise ValueError(f'expected 720p 8-bit I420 output, got {header[:120]!r}')
    size = WIDTH * HEIGHT * 3 // 2
    hashes = []
    for i in range(FRAMES):
        if not re.fullmatch(rb'FRAME(?: [^\n]*)?\n', stream.readline(1024)):
            raise ValueError(f'missing frame {i}')
        frame = stream.read(size)
        if len(frame) != size:
            raise ValueError(f'truncated frame {i}')
        hashes.append(hashlib.sha256(frame).digest())
    if stream.read(1) or len(set(hashes)) != FRAMES:
        raise ValueError('unexpected extra data or repeated frames')
    return hashes


def decode(work, backend):
    if backend in ('vp9', 'vp9_v4l2m2m'):
        env = None
        cmd = [*FFMPEG, '-threads', '2', '-c:v', backend, '-i', 'input.webm', '-an',
               '-fps_mode', 'passthrough', '-pix_fmt', 'yuv420p', '-f', 'yuv4mpegpipe', 'frames.y4m']
    else:
        env = gst_environment(work, hardware=backend == 'v4l2vp9dec')
        cmd = ['gst-launch-1.0', '-q', 'filesrc', 'location=input.webm', '!', 'matroskademux', '!',
               backend, '!', 'videoconvert', '!', 'video/x-raw,format=I420', '!', 'y4menc', '!',
               'filesink', 'location=frames.y4m']
    start = time.monotonic()
    subprocess.run(cmd, env=env, cwd=work, check=True, timeout=90)
    seconds = time.monotonic() - start
    path = work / 'frames.y4m'
    with path.open('rb') as stream:
        hashes = frame_hashes(stream)
    path.unlink()
    return hashes, seconds


def run(work, mode):
    backend = {'software': 'vp9dec', 'iris-gst': 'v4l2vp9dec', 'iris-ffmpeg': 'vp9_v4l2m2m'}[mode]
    if shutil.disk_usage(work).free < 256 * 1024**2:
        raise ValueError('need 256 MiB available for the temporary raw video')
    if mode != 'software':
        device = iris_device()
    subprocess.run([*FFMPEG, '-f', 'lavfi', '-i', f'testsrc2=size={WIDTH}x{HEIGHT}:rate=30',
                    '-frames:v', str(FRAMES), '-pix_fmt', 'yuv420p', '-c:v', 'libvpx-vp9', '-profile:v', '0',
                    '-deadline', 'realtime', '-cpu-used', '8', '-threads', '2', '-lag-in-frames', '0',
                    '-b:v', '2M', 'input.webm'], cwd=work, timeout=90, check=True)
    expected, ref_s = decode(work, 'vp9')
    if mode != 'software' and iris_device() != device:
        raise ValueError('device changed during reference generation')
    actual, test_s = decode(work, backend)
    mismatch = [idx for idx, frame in enumerate(actual) if frame != expected[idx]]
    report = {'reference': 'ffmpeg:vp9', 'test': backend, 'mode': mode, 'frames': len(actual),
              'mismatch_indices': mismatch, 'reference_pipeline_s': ref_s, 'test_pipeline_s': test_s,
              'frame_sequence_sha256': hashlib.sha256(b''.join(actual)).hexdigest()}
    if mode != 'software':
        # Sampling after the decoder closes is not a suspend experiment.
        time.sleep(5)
        if iris_device() != device:
            raise ValueError('device changed during decode')
        report['runtime_after_close'] = (device / 'power/runtime_status').read_text().strip()
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('software', 'iris-gst', 'iris-ffmpeg'))
    args = parser.parse_args()
    try:
        with tempfile.TemporaryDirectory(prefix='denali-vp9-') as work:
            report = run(Path(work), args.mode)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        parser.exit(2, f'VP9 test failed: {exc}\n')
    print(json.dumps(report, indent=2))
    return int(bool(report['mismatch_indices']) or report.get('runtime_after_close', 'suspended') != 'suspended')


if __name__ == '__main__':
    raise SystemExit(main())
