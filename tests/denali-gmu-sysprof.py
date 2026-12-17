#!/usr/bin/env python3
"""Compile the selected DRM/MSM and PM helpers with a userspace-only fixture."""

import argparse
import re
import subprocess
import tempfile
from pathlib import Path


def function(source, name):
    match = re.search(rf'^(?:static )?(?:inline )?(?:bool|int|void)\s+{name}\([^);]*\)\n\{{',
                      source, re.MULTILINE)
    if not match:
        raise ValueError(f'missing {name}')
    return source[match.start():source.index('\n}', match.end()) + 2]


def extract(root):
    msm = root / 'drivers/gpu/drm/msm'
    runtime = (root / 'drivers/base/power/runtime.c').read_text()
    header = (root / 'include/linux/pm_runtime.h').read_text()
    yield from (function(runtime, name) for name in (
        'rpm_drop_usage_count', '__pm_runtime_idle', '__pm_runtime_suspend',
        '__pm_runtime_resume', 'pm_runtime_get_conditional', 'pm_runtime_get_if_active'))
    yield from (function(header, name) for name in (
        'pm_runtime_get', 'pm_runtime_get_sync', 'pm_runtime_put',
        '__pm_runtime_put_autosuspend', 'pm_runtime_put_autosuspend'))
    start = header.index('DEFINE_GUARD(pm_runtime_active,')
    yield header[start:header.index(';', start) + 1]
    for file, name in [
        ('msm_gpu.h', 'msm_gpu_sysprof_no_ifpc'),
        ('adreno/a6xx_gmu.c', 'a6xx_gmu_sysprof_setup'),
        ('msm_submitqueue.c', 'msm_context_set_sysprof'),
        ('msm_drv.c', 'msm_postclose'),
    ]:
        yield function((msm / file).read_text(), name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kernel', type=Path)
    parser.add_argument('fixture', type=Path)
    parser.add_argument('variant', choices=('daily', 'upstream'))
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / 'sysprof-under-test.h').write_text('\n\n'.join(extract(args.kernel)) + '\n')
        exe = work / 'sysprof'
        subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror', '-UNDEBUG',
                        f"-DUPSTREAM={int(args.variant == 'upstream')}", '-I', tmp,
                        str(args.fixture), '-o', str(exe)], check=True)
        subprocess.run([str(exe)], check=True)


if __name__ == '__main__':
    main()
