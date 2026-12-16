// SPDX-License-Identifier: GPL-2.0-only
// Denali WCN7850: real pinned direct DMA and QMI branches, simulated page
// providers and firmware transport. No MMIO, radios or live allocations.
#include <assert.h>
#include <errno.h>
#include <limits.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef uint8_t u8;
typedef uint32_t u32, gfp_t;
typedef uint64_t u64, dma_addr_t, phys_addr_t;
struct device { u64 coherent_dma_mask, bus_dma_limit; };
struct qmi_response_type_v01 { unsigned result, error; };
#ifndef __always_inline
#define __always_inline inline __attribute__((always_inline))
#endif
#ifndef __attribute_const__
#define __attribute_const__ __attribute__((const))
#endif
#define __iomem
#define BITS_PER_LONG 64
#define PAGE_SHIFT 12
#define PAGE_SIZE (1UL << PAGE_SHIFT)
#define MAX_PAGE_ORDER 10
#define ilog2(x) (63 - __builtin_clzll(x))
#define fls64(x) ((x) ? 1 + ilog2(x) : 0)
#define ALLOC_NOLOCK 1
#define pcp_allowed_order(order) (abort(), false)
#define WARN_ON_ONCE_GFP(cond, gfp) ((void)(gfp), (cond))
#define WARN_ON_ONCE(cond) assert(!(cond))
#define DMA_MAPPING_ERROR UINT64_MAX
#define DMA_BIT_MASK(bits) (UINT64_MAX >> (64 - (bits)))
#define min_not_zero(a, b) (!(b) || (a) < (b) ? (a) : (b))
#define force_dma_unencrypted(dev) false
#define phys_to_dma_direct(dev, phys, unencrypted) ((void)(unencrypted), (phys))
#include "types.inc"

// Assume coherent direct DMA with the live identity range. Even a successful
// high CMA grant must pass the kernel's mask check. Model the best case for
// buddy: low aligned memory is always available up to its actual order cap.
struct page { phys_addr_t phys; size_t size; u8 data[]; };
static unsigned outstanding, cma_returns, buddy_attempts, dma_calls;
static bool low_cma, force_failure, misalign;
static u64 next_low = 0x90000000;
static struct page *grant(size_t size, bool high)
{
    struct page *p = calloc(1, sizeof(*p) + size);
    assert(p);
    p->size = size;
    p->phys = high ? 1ULL << 32 : next_low + (misalign ? PAGE_SIZE : 0);
    if (!high)
        next_low += 8UL << 20;
    outstanding++;
    return p;
}
static void release(struct page *p, size_t size)
{
    assert(outstanding && p && p->size == size);
    outstanding--;
    free(p);
}
static struct page *buddy(size_t size, gfp_t flags)
{
    buddy_attempts++;
    if (!alloc_order_allowed(flags, get_order(size), 0) || force_failure)
        return NULL;
    return grant(size, false);
}
#define PAGE_ALIGNED(size) (!((size) % PAGE_SIZE))
#define GFP_DMA 1
#define GFP_DMA32 2
#define IS_ENABLED(option) 1
#define dev_to_node(dev) 0
#define dma_direct_optimal_gfp_mask(dev, limit) (*(limit) = (dev)->coherent_dma_mask, GFP_DMA)
#define dma_alloc_contiguous(dev, size, gfp) grant(size, !low_cma)
#define page_to_phys(p) ((p)->phys)
#define PageHighMem(p) false
#define dma_free_contiguous(dev, p, size) do { cma_returns++; release(p, size); } while (0)
#define alloc_pages_exact_nid(node, size, gfp) ((void)(node), buddy(size, gfp))
#define virt_to_phys(va) (((struct page *)(va))->phys)
#define free_pages_exact(va, size) release(va, size)
#define virt_to_page(va) ((struct page *)(va))
#include "direct.inc"

static void *dma_alloc_coherent(struct device *dev, size_t size, dma_addr_t *addr, gfp_t gfp)
{
    dma_calls++;
    struct page *page = __dma_direct_alloc_pages(dev, size, gfp, true);
    if (!page)
        return NULL;
    *addr = page->phys;
    return page->data;
}
static void dma_free_coherent(struct device *dev, size_t size, void *ptr, dma_addr_t addr)
{
    struct page *p = (struct page *)((u8 *)ptr - offsetof(struct page, data));
    assert(p->phys == addr && addr <= dev->coherent_dma_mask);
    release(p, size);
}

#define MAX_SEG ATH12K_QMI_WLANFW_MAX_NUM_MEM_SEG_V01
struct ath12k_hw_group {
    unsigned num_started;
    struct { bool init_done; int mlo_mem_size; struct target_mem_chunk chunk[MAX_SEG]; } mlo_mem;
};
struct ath12k_base {
    struct ath12k_hw_group *ag;
    struct device *dev;
    struct { unsigned qmi_max_chunk_size; } *hw_params;
    struct { bool target_mem_delayed; u32 mem_seg_count; struct target_mem_chunk target_mem[MAX_SEG]; } qmi;
};
struct qmi_txn { struct qmi_wlanfw_respond_mem_resp_msg_v01 *reply; };
static struct qmi_wlanfw_respond_mem_req_msg_v01 sent;
static struct qmi_response_type_v01 status;
static int transport_error;
static char warning[160];
#define ath12k_dbg(...) ((void)0)
#define ath12k_err(...) ((void)0)
#define ath12k_warn(ab, ...) snprintf(warning, sizeof(warning), __VA_ARGS__)
#define test_bit(...) false /* no fixed-memory or MLO regions in these inputs */
#define ath12k_qmi_free_mlo_mem_chunk(ab, chunk, idx) do { (void)(idx); abort(); } while (0)
#define iounmap(...) abort()
#define GFP_KERNEL 0
#define __GFP_NOWARN 4
#define IS_ALIGNED(x, a) (!((x) % (a)))
#define ALIGN(x, a) (((x) + (a) - 1ULL) & ~((a) - 1ULL))
#define mutex_lock(...) ((void)0)
#define mutex_unlock(...) ((void)0)
#define kzalloc_obj(obj) calloc(1, sizeof(obj))
#define kfree free
#define QMI_RESULT_SUCCESS_V01 0
#define qmi_txn_init(handle, txn, ei, resp) ((txn)->reply = (resp), 0)
#define qmi_send_request(handle, addr, txn, cmd, len, ei, req) (sent = *(req), transport_error)
#define qmi_txn_cancel(...) ((void)0)
#define qmi_txn_wait(txn, timeout) ((txn)->reply->resp = status, 0)
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wsign-compare"
#include "driver.inc"
#pragma GCC diagnostic pop

int main(void)
{
    struct device dev = { .coherent_dma_mask = DMA_BIT_MASK(32) };
    struct ath12k_hw_group ag = {};
    struct ath12k_base ab = { .ag = &ag, .dev = &dev };
    typeof(*ab.hw_params) params = { .qmi_max_chunk_size = SZ_512K };
    ab.hw_params = &params;
    struct target_mem_chunk *chunks = ab.qmi.target_mem;
    const u32 big = 7274496;
    assert(get_order(big) == 11 && get_order(big - SZ_64K + PAGE_SIZE) == 11);
    assert(alloc_order_allowed(0, 10, 0) && !alloc_order_allowed(0, 11, 0));
    assert(HOST_DDR_REGION_TYPE == 1);
    ab.qmi.mem_seg_count = 1;
    chunks[0].type = HOST_DDR_REGION_TYPE;
    chunks[0].size = big;
    assert(!ath12k_qmi_alloc_target_mem_chunk(&ab));
    assert(dma_calls == 1 && cma_returns == 1 && buddy_attempts == 1 && !outstanding);
    assert(ab.qmi.target_mem_delayed && !chunks[0].v.addr);
    assert(strstr(warning, "7274496 B type 1"));
    sent.mem_seg_len = UINT_MAX;
    status.result = 1;
    assert(!ath12k_qmi_respond_fw_mem_request(&ab) && !sent.mem_seg_len);
    status.error = 7;
    assert(ath12k_qmi_respond_fw_mem_request(&ab) == -EINVAL);
    status = (struct qmi_response_type_v01){};
    transport_error = -EIO;
    assert(ath12k_qmi_respond_fw_mem_request(&ab) == -EIO);
    transport_error = 0;

    // One possible firmware retry, not a claim about the actual partition.
    ab.qmi.mem_seg_count = (big + SZ_512K - 1) / SZ_512K;
    assert(ab.qmi.mem_seg_count == 14 && ab.qmi.mem_seg_count <= MAX_SEG);
    for (unsigned i = 0; i < ab.qmi.mem_seg_count; i++) {
        chunks[i].type = HOST_DDR_REGION_TYPE;
        chunks[i].size = i == 13 ? big % SZ_512K : SZ_512K;
    }
    assert(!ath12k_qmi_alloc_target_mem_chunk(&ab));
    assert(!ab.qmi.target_mem_delayed && outstanding == 14);
    assert(!ath12k_qmi_respond_fw_mem_request(&ab) && sent.mem_seg_len == 14);
    u32 sum = 0;
    for (unsigned i = 0; i < sent.mem_seg_len; i++) {
        assert(sent.mem_seg[i].addr && IS_ALIGNED(sent.mem_seg[i].addr, SZ_64K));
        assert(sent.mem_seg[i].addr == chunks[i].paddr && sent.mem_seg[i].type == 1);
        sum += sent.mem_seg[i].size;
    }
    assert(sum == big);
    unsigned previous = dma_calls;
    assert(!ath12k_qmi_alloc_target_mem_chunk(&ab) && dma_calls == previous);
    ath12k_qmi_free_target_mem_chunk(&ab);
    assert(!outstanding);

    // A second large segment failing must release the first, even on the
    // special path that calls cleanup twice. Small failures stay fatal.
    ab.qmi.mem_seg_count = 2;
    chunks[0].size = SZ_512K;
    chunks[1].size = big;
    assert(!ath12k_qmi_alloc_target_mem_chunk(&ab) && ab.qmi.target_mem_delayed && !outstanding);
    ab.qmi.mem_seg_count = 1;
    chunks[0].size = SZ_512K;
    force_failure = true;
    assert(ath12k_qmi_alloc_target_mem_chunk(&ab) == -ENOMEM && !ab.qmi.target_mem_delayed && !outstanding);
    force_failure = false;

    // Control: addressable CMA can serve even order 11. 512 KiB is not a
    // request limit. Also check the second, overallocated, alignment path.
    low_cma = true;
    for (unsigned i = 0; i < 2; i++) {
        misalign = i;
        previous = dma_calls;
        chunks[0].size = big;
        assert(!ath12k_qmi_alloc_target_mem_chunk(&ab) && !ab.qmi.target_mem_delayed);
        assert(dma_calls == previous + 1 + i && outstanding == 1);
        assert(chunks[0].total_size == big + i * (SZ_64K - PAGE_SIZE));
        assert(IS_ALIGNED(chunks[0].paddr, SZ_64K));
        assert(!ath12k_qmi_respond_fw_mem_request(&ab) && sent.mem_seg_len == 1);
        assert(sent.mem_seg[0].size == big && sent.mem_seg[0].addr == chunks[0].paddr);
        ath12k_qmi_free_target_mem_chunk(&ab);
        assert(!outstanding);
    }
    puts("WCN7850: high CMA rejected, order 11, delayed response, synthetic retry, reuse and low CMA controls OK");
}
