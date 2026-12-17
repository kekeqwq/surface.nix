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
LID = '8cdce6b89e79d658873c47238d92038acf35073bd529188155f1c26e75ffad7a'
INPUT = {
    'drivers/input/input.c': 'f68821ecc4c7d71ff7431d9a6f1e6418d5b76a4a23420a80984a68775ba34f77',
    'include/linux/input.h': 'e1dc0c674056438e33bc55b9701ae9fc7624f3193ced280d2c36a1fa2980d3bf',
    'include/linux/device-id/input.h': 'e4d6c1e4f15a4f533c345c07a189749c025918bd707773c800e6736415f51157',
    'include/uapi/linux/input-event-codes.h': 'c51a642306313045e83b853c729902eadf50856c3af5e260bbfc762e54e798ae',
    'drivers/of/base.c': 'dfdd57270d1d5a5e4a57d55674b35a4f4051c8553b782ca776235acc44d8e4e1',
    'include/linux/of.h': '945f42ee378ec738c948f9164bc9aca5ac0a7b83fd9a71e31b5591b2964dcf66',
}


def source(path, digest):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f'review {path}')
    return data.decode()


def function(data, name):
    kind = r'(?:(?:bool|int|unsigned int|void|irqreturn_t) |const struct input_device_id \*|struct device_node \*)'
    match = re.search(rf'^(?:static )?(?:inline )?{kind}{name}\([^;{{]+\n\{{', data, re.MULTILINE)
    if not match:
        raise ValueError(f'missing {name}')
    return data[match.start():data.index('\n}', match.end()) + 2]


def input_helpers(kernel, root):
    core, header, ids, codes, tree, of = (source(kernel / path, digest) for path, digest in INPUT.items())
    types = [ids, codes]
    for name in ('input_value', 'input_handler', 'input_handle'):
        start = header.index(f'struct {name} {{')
        types.append(header[start:header.index('\n};', start) + 3])
    (root / 'input-types.h').write_text('\n'.join(types) + '\n')
    names = (
        'input_match_device_id', 'input_match_device', 'input_start_device',
        'input_grab_device', '__input_release_device', 'input_release_device', 'input_open_device', 'input_close_device',
        'input_handler_for_each_handle', 'input_handle_events_default', 'input_handle_events_filter',
        'input_handle_events_null', 'input_handle_setup_event_handler', 'is_event_supported',
        'input_pass_values', 'input_get_disposition', 'input_event_dispose', 'input_handle_event',
        'input_event', 'input_inhibit_device', 'input_uninhibit_device', 'input_disconnect_device',
    )
    flags = core[core.index('#define INPUT_IGNORE_EVENT'):core.index('static int input_handle_abs_event')]
    sync = next(line for line in core.splitlines() if line.startswith('static const struct input_value input_value_sync'))
    children = tree[tree.index('#define __for_each_child_of_node('):]
    return '\n\n'.join([
        flags, sync, *(function(core, name) for name in names),
        function(tree, '__of_get_next_child'), children[:children.index('\n\n')],
        # rc4 compares strlen() with int len in this helper.
        '#pragma GCC diagnostic push', '#pragma GCC diagnostic ignored "-Wsign-compare"',
        function(tree, '__of_find_node_by_path'), '#pragma GCC diagnostic pop',
        function(tree, '__of_find_node_by_full_path'),
        function(of, 'of_find_node_by_path'),
    ])


def extract(queue, api, touch, helpers=None):
    worker = function(queue, 'process_one_work')
    clear = 'set_work_pool_and_clear_pending(work, pool->id, pool_offq_flags(pool));'
    if worker.count(clear) != 1 or worker.index(clear) >= worker.index('worker->current_func(work);'):
        raise ValueError('review dequeue order')
    yield from (line for line in touch.splitlines() if line.startswith('#define G6TS_RECOVERY_'))
    for data, names in (
        (queue, ('set_work_pool_and_clear_pending', 'queue_delayed_work_on')),
        (api, ('queue_delayed_work', 'schedule_delayed_work')),
    ):
        for name in names:
            yield function(data, name)
    if helpers is not None:
        yield helpers
        yield '#include "denali-lid-retry.h"'
    for name in ('g6ts_panel_enabled', 'g6ts_panel_disabling', 'g6ts_panel_pause', 'g6ts_recovery_work'):
        yield function(touch, name)


def run(kernel, touch, control, candidate, fixture, lid_cases=None, input_shim=None):
    queue, api = (source(kernel / path, HASHES[path]) for path in (QUEUE, API))
    code = source(touch, LID if lid_cases else TOUCH)
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        helpers = None
        variants = [(0, control), (1, candidate)]
        if lid_cases:
            helpers = input_helpers(kernel, root)
            (root / 'denali-lid-retry.h').write_bytes((touch.parent / 'denali-lid-retry.h').read_bytes())
            (root / 'replay.c').write_bytes(fixture.read_bytes())
            (root / 'input-shim.h').write_bytes(input_shim.read_bytes())
            lifecycle = ('g6ts_parse_pm_mode', 'g6ts_note_panel_reset_locked', 'g6ts_note_host_fault_locked',
                         'g6ts_interrupt_thread', 'g6ts_suspend', 'g6ts_resume', 'g6ts_remove')
            (root / 'lifecycle.h').write_text('\n\n'.join(function(code, name) for name in lifecycle) + '\n')
            fixture = lid_cases
            variants = [(1, candidate)]
        (root / 'under-test.h').write_text('\n\n'.join(extract(queue, api, code, helpers)) + '\n')
        for claim, header in variants:
            (root / 'gate.h').write_bytes(header.read_bytes())
            exe = root / 'replay'
            subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror', '-Wno-unused-parameter',
                            '-UNDEBUG', f'-DCLAIM={claim}', '-I', temp, str(fixture), '-o', str(exe)], check=True)
            subprocess.run([str(exe)], check=True)


if __name__ == '__main__':
    run(*map(Path, sys.argv[1:]))
