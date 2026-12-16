"""Run the Denali APR/AudioReach probe paths from a patched kernel, without a DSP."""

import argparse
import re
import subprocess
import tempfile
from pathlib import Path


def function(src, name):
    # Only top-level definitions, not prototypes, comments or call sites.
    pattern = r'^(?:static )?(?:inline )?(?:void|int|bool|u16) \*?' + name + r'\([^;{}]*\)\n\{'
    head, = re.finditer(pattern, src, re.MULTILINE)
    return src[head.start():src.index('\n}', head.end()) + 2] + '\n'


def structure(src, name):
    head, = re.finditer(r'^struct ' + name + r' +\{', src, re.MULTILINE)
    return src[head.start():src.index(';', src.index('\n}', head.end())) + 1] + '\n'


def ordered(src, *parts):
    pos = 0
    for part in parts:
        pos = src.index(part, pos) + len(part)


def extract(root, candidate):
    qdsp = root / 'sound/soc/qcom/qdsp6'
    apr = (root / 'drivers/soc/qcom/apr.c').read_text()
    api = (root / 'include/linux/soc/qcom/apr.h').read_text()
    apm, prm, audio, hdr, dai = ((qdsp / name).read_text() for name in
                                 ('q6apm.c', 'q6prm.c', 'audioreach.c', 'audioreach.h', 'q6apm-dai.c'))
    # Don't test a different ordering than the FullIO backport actually uses.
    ordered(function(apr, 'apr_remove'), 'device_for_each_child(', 'destroy_workqueue(')
    ordered(function(apr, 'apr_add_device'), 'svc->priv = adev;', 'idr_alloc(', 'device_add(',
            'out_remove_idr:', 'idr_remove(', 'spin_unlock(', 'flush_workqueue(', 'put_device(')
    for name in ['q6apm_dai_close', 'q6apm_fullio_reference_recycle']:
        ordered(function(dai, name), 'q6apm_pcm_watermark_enable(prtd, false);', 'cancel_work_sync(',
                'q6apm_fullio_pcm_stop(', 'q6apm_graph_close(')
    trigger = function(dai, 'q6apm_dai_trigger')
    if any(call in trigger for call in ['q6apm_graph_close(', 'gpr_free_port(', 'cancel_work_sync(', 'flush_workqueue(']):
        raise ValueError('do not drain the RX workqueue from a PCM trigger')
    if candidate:
        ordered(function(apr, 'apr_device_probe'), 'spin_lock_irqsave(', 'adev->svc.callback = adrv->gpr_callback;',
                'spin_unlock_irqrestore(', 'adrv->probe(', 'spin_lock_irqsave(', 'adev->svc.callback = NULL;',
                'spin_unlock_irqrestore(', 'flush_workqueue(')
        ordered(function(apr, 'gpr_do_rx_callback'), 'spin_lock_irqsave(', 'idr_find(', 'callback = svc->callback;',
                'priv = svc->priv;', 'spin_unlock_irqrestore(', 'callback(&resp, priv, 0);')
        ordered(function(apm, 'apm_probe'), 'init_completion(', 'init_waitqueue_head(', 'idr_init(&apm->modules_idr);',
                'smp_store_release(&dev->driver_data, apm);', 'q6apm_get_apm_state(')
        ordered(function(prm, 'prm_probe'), 'init_waitqueue_head(', 'smp_store_release(&dev->driver_data, cc);',
                'q6apm_is_adsp_ready(')
        for file, prefix in [(apm, 'apm'), (prm, 'prm')]:
            ordered(function(file, prefix + '_callback'), 'smp_load_acquire(&gdev->dev.driver_data)', 'if (!' + prefix)

    api = api[api.index('#define APR_HDR_LEN'):api.index('#define to_apr_driver')]
    for name in ['apr', 'gpr']:
        api += (root / f'include/dt-bindings/soc/qcom,{name}.h').read_text()
    for src, names in [(hdr, ['apm_cmd_header', 'apm_module_param_data', 'apm_cmd_rsp_shared_mem_map_regions']),
                       (prm, ['q6prm']), (apm, ['q6apm_fullio_get'])]:
        api += ''.join(structure(src, name) for name in names)
    api += '\n'.join(line for src in (hdr, apm, prm) for line in src.splitlines() if line.startswith(
        ('#define APM_CMD_', '#define APM_MMAP_', '#define APM_MODULE_INSTANCE_ID', '#define APM_MODULE_PARAM_DATA_SIZE',
         '#define Q6APM_FULLIO_OOB_TOKEN', '#define PRM_CMD_'))) + '\n'

    code = ''
    for src, names in [
        (apr, ['gpr_free_port', 'pkt_router_send_svc_pkt', 'gpr_send_pkt', 'gpr_send_port_pkt',
               'apr_do_rx_callback', 'gpr_do_rx_callback', 'apr_device_probe', 'apr_device_remove']),
        (hdr, ['audioreach_gpr_dest_domain']),
        (audio, ['__audioreach_alloc_pkt', 'audioreach_alloc_apm_cmd_pkt', 'audioreach_send_cmd_sync']),
        (apm, ['q6apm_send_cmd_sync', 'q6apm_get_apm_state', 'q6apm_is_adsp_ready', 'q6apm_fullio_readback',
               'q6apm_fullio_oob_reply', 'apm_probe', 'apm_callback', 'q6apm_fullio_mute_invalidate_locked',
               'q6apm_fullio_mute_invalidate', 'q6apm_graph_close']),
        (prm, ['prm_callback', 'prm_probe']),
    ]:
        code += ''.join(function(src, name) for name in names)
    return api, code


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('stage', choices=['daily', 'candidate'])
    parser.add_argument('fixture', type=Path)
    parser.add_argument('--cc', default='cc')
    parser.add_argument('--sanitize', action='store_true')
    args = parser.parse_args()
    candidate = args.stage == 'candidate'
    api, code = extract(args.source, candidate)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / 'apr-api.h').write_text(api)
        (work / 'apr-code.h').write_text(code)
        exe = work / 'replay'
        flags = ['-fsanitize=address,undefined', '-fno-sanitize-recover=all'] if args.sanitize else []
        subprocess.run([args.cc, '-std=gnu11', '-O2', '-Wall', '-Wextra', '-Werror', '-Wno-unused-parameter',
                        '-Wno-sign-compare', '-pthread', '-UNDEBUG', *flags, f'-DCANDIDATE={int(candidate)}',
                        '-I', work, args.fixture, '-o', exe], check=True)
        subprocess.run([exe], check=True, timeout=10)


if __name__ == '__main__':
    main()
