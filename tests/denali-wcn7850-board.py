"""Replay the pinned ath12k board lookup on public firmware, without a radio."""

import hashlib
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SOURCES = ('hw.h', 'qmi.h', 'core.h', 'pci.c', 'wifi7/pci.c', 'core.c')
EXACT = 'd4f92e9f11bc530d7287f346b96ad3f7e56e6ad6c12f2a0977b267a0ee274a6a'
FALLBACK = '0ef5f6f3cb124f33c6de52371819ccd7c13763ceb86d476a178fd56e4cdc26a3'
REGDB = 'ada3f31b2e57af3e7a9afd3eab7b26a8067a0132cbad3212e02bb3f1f218c459'


def section(text, start, end):
    if text.count(start) != 1:
        raise ValueError(f'expected one kernel source anchor: {start}')
    pos = text.index(start)
    return text[pos:text.index(end, pos)]


def harness(sources):
    hw, qmi, header, pci, wifi7, core = sources
    for field in ('vendor', 'device', 'subsystem_vendor', 'subsystem_device'):
        if pci.count(f'ab->id.{field} = pdev->{field};') != 1:
            raise ValueError('recheck PCI identity handling')
    if not re.search(r'case WCN7850_DEVICE_ID:\s+ab->id.bdf_search = ATH12K_BDF_SEARCH_BUS_AND_BOARD;', wifi7):
        raise ValueError('recheck WCN7850 board selection')
    macros = []
    for name in ('QMI_BDF_EXT_STR_LENGTH', 'BOARD_ID_DEFAULT', 'BOARD_MAGIC', 'BOARD_API2_FILE',
                 'DEFAULT_BOARD_FILE', 'REGDB_FILE_NAME'):
        line, = re.findall(r'^#define ATH12K_' + name + r'\s+.+$', hw + '\n' + qmi, re.MULTILINE)
        macros.append(line)
    return '\n'.join([
        PRELUDE, *macros,
        section(hw, 'struct ath12k_fw_ie {', 'static inline const char *ath12k_bd_ie_type_str'),
        section(hw, 'static inline const char *ath12k_bd_ie_type_str', '\n}') + '\n}',
        section(header, 'struct ath12k_board_data {', 'struct ath12k_reg_freq {'),
        section(header, 'enum ath12k_bdf_search {', '\n};') + '\n};',
        section(header, 'static inline const char *ath12k_bus_str(', 'static inline struct ath12k_hw *ath12k_hw_to_ah('),
        IO,
        section(core, 'static int __ath12k_core_create_board_name(', 'const struct firmware *ath12k_core_firmware_request('),
        section(core, 'void ath12k_core_free_bdf(', 'u32 ath12k_core_get_max_station_per_radio('),
        MAIN,
    ])


PRELUDE = r'''
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#if __BYTE_ORDER__ != __ORDER_LITTLE_ENDIAN__
#error Denali board replay requires a little-endian host
#endif
typedef uint8_t u8;
typedef uint32_t __le32;
#define le32_to_cpu(n) (n)
#define ALIGN(n, a) (((n) + (a) - 1) & ~((a) - 1))
#define scnprintf snprintf
#define IS_ERR(p) (!(p))
#define PTR_ERR(p) (-ENOENT)
#define release_firmware(...) ((void)0)
#define ath12k_dbg_dump(...) ((void)0)
#define ath12k_warn(...) ((void)0)
#define ath12k_err(...) ((void)0)
#define ath12k_dbg(ab, level, ...) do { if (0) fprintf(stderr, __VA_ARGS__); } while (0)
#define ath12k_core_create_firmware_path(ab, name, buf, size) snprintf(buf, size, "%s", name)
enum ath12k_bus { ATH12K_BUS_PCI, ATH12K_BUS_AHB };
struct firmware { size_t size; u8 *data; };
'''

IO = r'''
struct ath12k_base {
    struct { unsigned vendor, device, subsystem_vendor, subsystem_device; enum ath12k_bdf_search bdf_search; } id;
    struct { struct { unsigned chip_id, board_id; char bdf_ext[ATH12K_QMI_BDF_EXT_STR_LENGTH]; } target; } qmi;
    struct { enum ath12k_bus bus; } hif;
    struct { struct { const char *dir; } fw; } *hw_params; /* debug message only */
};
static struct firmware api2, api1;
static unsigned requests2, requests1;
static const struct firmware *ath12k_core_firmware_request(struct ath12k_base *ab, const char *name)
{
    if (!strcmp(name, "board-2.bin")) { requests2++; return &api2; }
    if (!strcmp(name, "board.bin")) { requests1++; return &api1; }
    return NULL;
}
static void load(const char *path, struct firmware *fw)
{
    FILE *f = fopen(path, "rb");
    assert(f && !fseek(f, 0, SEEK_END));
    long size = ftell(f);
    assert(size > 0 && size <= 16 * 1024 * 1024);
    rewind(f);
    fw->size = size;
    fw->data = malloc(size);
    assert(fw->data && fread(fw->data, 1, size, f) == fw->size);
    assert(!fclose(f));
}
'''

MAIN = r'''
int main(int argc, char **argv)
{
    assert(argc == 4);
    load(argv[1], &api2);
    load(argv[2], &api1);
    struct ath12k_base ab = {
        .id = {0x17cb, 0x1107, 0x17cb, 0x1107, ATH12K_BDF_SEARCH_BUS_AND_BOARD},
        .qmi.target = {.chip_id = 2, .board_id = 255},
        .hif.bus = ATH12K_BUS_PCI,
    };
    struct ath12k_board_data bd = {0};
    const char *mode = argv[3];
    if (!strcmp(mode, "variant")) strcpy(ab.qmi.target.bdf_ext, "not-a-real-variant");
    if (!strcmp(mode, "reference")) ab.id.subsystem_device = 0x3378;
    if (!strcmp(mode, "missing")) ab.id.subsystem_device = 0xffff;
    if (!strcmp(mode, "other-id")) ab.qmi.target.board_id = 0x1234;
    int ret = !strcmp(mode, "regdb") ? ath12k_core_fetch_regdb(&ab, &bd) : ath12k_core_fetch_bdf(&ab, &bd);
    assert(!ret && bd.data && bd.len);
    // BUS_AND_BOARD drops a variant, but does not substitute board ID 255.
    bool fallback = !strcmp(mode, "missing") || !strcmp(mode, "other-id");
    assert(requests1 == fallback && bd.fw == (fallback ? &api1 : &api2));
    assert(requests2 == ((!strcmp(mode, "exact") || !strcmp(mode, "reference")) ? 1 : 2));
    assert(fwrite(bd.data, 1, bd.len, stdout) == bd.len);
    ath12k_core_free_bdf(&ab, &bd);
    free(api2.data);
    free(api1.data);
    return 0;
}
'''


def check(sources, container, fallback):
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp) / 'lookup'
        subprocess.run([os.environ.get('CC', 'cc'), '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                        '-Wno-unused-parameter', '-UNDEBUG',
                        '-x', 'c', '-', '-o', exe], input=harness(sources), text=True, check=True)
        for mode, digest in [('exact', EXACT), ('variant', EXACT), ('reference', FALLBACK),
                             ('missing', FALLBACK), ('other-id', FALLBACK), ('regdb', REGDB)]:
            data = subprocess.check_output([exe, container, fallback, mode])
            actual = hashlib.sha256(data).hexdigest()
            if actual != digest:
                raise ValueError(f'{mode}: unexpected SHA-256 {actual}')
            print(mode, len(data), actual)


if __name__ == '__main__':
    root, container, fallback = map(Path, sys.argv[1:])
    check([(root / f).read_text() for f in SOURCES], container, fallback)
