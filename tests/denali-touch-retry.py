"""Replay the panel follower and worker with rc4 delayed-work admission."""

import hashlib
import re
import subprocess
import sys
import tempfile
from pathlib import Path

QUEUE = 'kernel/workqueue.c'
API = 'include/linux/workqueue.h'
HASHES = {
    QUEUE: '5686def5d9d42d0c683a6ae421c13eb678b662c5ef96f37136e76d18d9baded4',
    API: '35606686a0a0acb1a36b05174c215ac9195e20bd0fd047c5ad5284bec0effcd6',
}
TOUCH = '8d8a393db31a321848c2acc42ad3b21f66f31f1c07ad2526a6cf8c39a3d1c59b'


def source(path, digest):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f'review {path}')
    return data.decode()


def function(data, name):
    match = re.search(rf'^(?:static )?(?:inline )?(?:bool|int|void) {name}\([^;{{]+\n\{{', data, re.MULTILINE)
    if not match:
        raise ValueError(f'missing {name}')
    return data[match.start():data.index('\n}', match.end()) + 2]


def extract(queue, api, touch):
    worker = function(queue, 'process_one_work')
    clear = 'set_work_pool_and_clear_pending(work, pool->id, pool_offq_flags(pool));'
    if worker.count(clear) != 1 or worker.index(clear) >= worker.index('worker->current_func(work);'):
        raise ValueError('review dequeue order')
    yield from (line for line in touch.splitlines() if line.startswith('#define G6TS_RECOVERY_'))
    for data, names in (
        (queue, ('set_work_pool_and_clear_pending', 'queue_delayed_work_on')),
        (api, ('queue_delayed_work', 'schedule_delayed_work')),
        (touch, ('g6ts_panel_enabled', 'g6ts_panel_disabling', 'g6ts_panel_pause', 'g6ts_recovery_work')),
    ):
        for name in names:
            yield function(data, name)


def run(kernel, touch, control, candidate, fixture):
    queue, api = (source(kernel / path, HASHES[path]) for path in (QUEUE, API))
    code = source(touch, TOUCH)
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        (root / 'under-test.h').write_text('\n\n'.join(extract(queue, api, code)) + '\n')
        for claim, header in enumerate((control, candidate)):
            (root / 'gate.h').write_bytes(header.read_bytes())
            exe = root / 'replay'
            subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror', '-Wno-unused-parameter',
                            '-UNDEBUG', f'-DCLAIM={claim}', '-I', temp, str(fixture), '-o', str(exe)], check=True)
            subprocess.run([str(exe)], check=True)


if __name__ == '__main__':
    run(*map(Path, sys.argv[1:]))
