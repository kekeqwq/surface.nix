"""Build a host-side WCN7850 QMI + direct DMA replay from the daily Linux pin."""

import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ATH = 'drivers/net/wireless/ath/ath12k/'
SOURCES = (ATH + 'qmi.h', ATH + 'qmi.c', ATH + 'wifi7/hw.c', ATH + 'pci.c', 'kernel/dma/direct.c',
           'include/linux/sizes.h', 'include/linux/mmzone.h', 'include/asm-generic/getorder.h', 'mm/page_alloc.c')


def section(source, start, end='\n}'):
    if source.count(start) != 1:
        raise ValueError(f'recheck kernel anchor: {start}')
    pos = source.index(start)
    return source[pos:source.index(end, pos) + len(end)]


def define(source, name):
    line, = re.findall(r'^#define\s+' + name + r'[ \t]+[^\n]+', source, re.MULTILINE)
    return line


def compile_and_run(sources, config):
    qmi_h, qmi, hw, pci, dma, sizes, zones, order, page = sources
    chip = section(hw, '.name = "wcn7850 hw2.0",', '\n\t},')
    required = ((chip, '.qmi_max_chunk_size = SZ_512K,'), (chip, '.supports_suspend = true,'),
                (pci, 'dma_set_coherent_mask(&pdev->dev, DMA_BIT_MASK(32));'),
                (page, 'if (!alloc_order_allowed(gfp, order, alloc_flags))'),
                (page, 'unsigned int order = get_order(size);'),
                (dma, 'page = __dma_direct_alloc_pages(dev, size, gfp & ~__GFP_ZERO, allow_highmem);'),
                (zones, '#define MAX_PAGE_ORDER CONFIG_ARCH_FORCE_MAX_ORDER'))
    for src, anchor in required:
        if anchor not in src:
            raise ValueError(f'recheck DMA and QMI assumptions: {anchor}')
    for line in ('CONFIG_ARCH_FORCE_MAX_ORDER=10', 'CONFIG_ARM64_4K_PAGES=y', 'CONFIG_DMA_CMA=y',
                 'CONFIG_CMA_ALIGNMENT=8', 'CONFIG_ZONE_DMA=y', 'CONFIG_ZONE_DMA32=y'):
        if line not in config.splitlines():
            raise ValueError(f'recheck kernel config: {line}')
    types = '\n'.join([
        define(sizes, 'SZ_64K'), define(sizes, 'SZ_512K'), define(qmi_h, 'ATH12K_QMI_WLANFW_MAX_NUM_MEM_SEG_V01'),
        section(qmi_h, 'struct target_mem_chunk {', '\n};'), section(qmi_h, 'enum ath12k_qmi_target_mem {', '\n};'),
        section(qmi_h, 'enum qmi_wlanfw_mem_type_enum_v01 {', '\n};'),
        section(qmi_h, 'struct qmi_wlanfw_mem_seg_resp_s_v01 {', 'struct qmi_response_type_v01 resp;\n};'),
        section(order, 'static __always_inline __attribute_const__ int get_order('),
        section(page, 'static inline bool alloc_order_allowed('), section(dma, 'bool dma_coherent_ok('),
    ])
    direct = section(dma, 'static struct page *__dma_direct_alloc_pages(')
    driver = '\n'.join([
        section(qmi, 'int ath12k_qmi_respond_fw_mem_request('),
        section(qmi, 'static void ath12k_qmi_free_target_mem_chunk('),
        section(qmi, 'static int ath12k_qmi_alloc_chunk('),
        section(qmi, 'static int ath12k_qmi_alloc_target_mem_chunk('),
    ])
    with tempfile.TemporaryDirectory() as tmp:
        for name, data in [('types', types), ('direct', direct), ('driver', driver)]:
            (Path(tmp) / (name + '.inc')).write_text(data + '\n')
        exe = Path(tmp) / 'qmi'
        subprocess.run([os.environ.get('CC', 'cc'), '-std=gnu11', '-Wall', '-Wextra', '-Werror', '-UNDEBUG',
                        '-I', tmp, Path(__file__).with_suffix('.c'), '-o', exe], check=True)
        subprocess.run([exe], check=True)


if __name__ == '__main__':
    root, cfg = map(Path, sys.argv[1:])
    compile_and_run([(root / p).read_text() for p in SOURCES], cfg.read_text())
