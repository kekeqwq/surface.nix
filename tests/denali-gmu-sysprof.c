// SPDX-License-Identifier: GPL-2.0-only
// Exercise the driver and RPM reference accounting without a DRM node or GPU.
// No timers, competing workers, actual locks or hardware are simulated here.
#include <assert.h>
#include <stdbool.h>
#include <errno.h>
#include <stdio.h>

enum { RPM_SUSPENDED, RPM_ACTIVE, RPM_ASYNC = 1, RPM_GET_PUT = 4, RPM_AUTO = 8 };
struct device {
	struct {
		int usage_count, disable_depth, runtime_status, child_count;
		bool ignore_children;
	} power;
	int sync, async, underflow;
	bool fail, needs_init;
};
static struct platform_device { struct device dev; } pdev;
#define pm (pdev.dev)
#define refs (pm.power.usage_count)
#define spin_lock_irqsave(lock, flags) ((flags) = 0)
#define spin_unlock_irqrestore(lock, flags) ((void)(flags))
#define trace_rpm_usage(dev, flags) ((void)0)
#define might_sleep_if(cond) ((void)0)
#define dev_warn(dev, ...) ((dev)->underflow++)
#define atomic_read(p) (*(p))
#define atomic_inc(p) (++*(p))
#define atomic_sub_return(n, p) (*(p) -= (n))
#define atomic_inc_not_zero(p) (*(p) && ++*(p))
#define pm_runtime_mark_last_busy(dev) ((void)0)
#define rpm_idle(dev, flags) 0
#define rpm_suspend(dev, flags) 0

static int rpm_resume(struct device *dev, int flags)
{
	bool async = flags & RPM_ASYNC;
	if (async)
		dev->async++;
	else
		dev->sync++;
	if (dev->power.disable_depth)
		return -EACCES;
	if (dev->fail)
		return -EIO;
	if (dev->power.runtime_status == RPM_ACTIVE)
		return 1;
	if (!async) {
		dev->power.runtime_status = RPM_ACTIVE;
		// a6xx_gmu_pm_resume() doesn't run msm_gpu_hw_init().
		dev->needs_init = true;
	}
	return 0;
}

#define DEFINE_GUARD(name, type, get, put) \
	static inline __attribute__((unused)) type take_##name(type _T) \
	{ get; return _T; } \
	static inline __attribute__((unused)) void drop_##name(type *p) \
	{ type _T = *p; put; }
#define guard(k) guard_##k
#define guard_rwsem_write(lock) ((void)(lock))
#define guard_pm_runtime_active(dev) \
	struct device *held __attribute__((cleanup(drop_pm_runtime_active))) = \
		take_pm_runtime_active(dev)
#define fallthrough __attribute__((fallthrough))
#define UERR(err, ...) (-(err))
#define refcount_read atomic_read
#define refcount_inc atomic_inc
#define refcount_dec(p) assert(--*(p) >= 1)

struct msm_gpu;
struct funcs { void (*sysprof_setup)(struct msm_gpu *, bool); };
struct msm_gpu {
	struct platform_device *pdev;
	struct funcs *funcs;
	int sysprof_active;
};
struct msm_context { int sysprof, ctxlock; bool closed; };
struct msm_drm_private { struct msm_gpu *gpu; };
struct drm_device { struct msm_drm_private *dev_private; };
struct drm_file { struct msm_context *driver_priv; };
static void context_close(struct msm_context *ctx) { ctx->closed = true; }

struct a6xx_gmu { bool status, lock; int sets, clears; };
struct adreno_gpu { struct a6xx_gpu *parent; };
static struct a6xx_gpu { struct a6xx_gmu gmu; } chip;
static struct adreno_gpu adreno = { &chip };
#define to_adreno_gpu(gpu) (&adreno)
#define to_a6xx_gpu(g) ((g)->parent)
#define mutex_lock(p) do { assert(!*(p)); *(p) = true; } while (0)
#define mutex_unlock(p) do { assert(*(p)); *(p) = false; } while (0)
#define test_and_set_bit(bit, p) __atomic_exchange_n(p, true, __ATOMIC_RELAXED)
#define test_and_clear_bit(bit, p) __atomic_exchange_n(p, false, __ATOMIC_RELAXED)
#define a6xx_gmu_set_oob(g, req) do { assert((g)->lock); (g)->sets++; } while (0)
#define a6xx_gmu_clear_oob(g, req) do { assert((g)->lock); (g)->clears++; } while (0)

#include "sysprof-under-test.h"

static struct funcs funcs = { a6xx_gmu_sysprof_setup };
static struct msm_gpu gpu = { &pdev, &funcs, 1 };

static void close_file(struct msm_context *ctx, struct msm_gpu *loaded)
{
	struct msm_drm_private priv = { loaded };
	struct drm_device drm = { &priv };
	struct drm_file file = { ctx };
	msm_postclose(&drm, &file);
	assert(ctx->closed && !ctx->sysprof);
}

static void reset(bool active)
{
	pm = (struct device){ .power.runtime_status = active ? RPM_ACTIVE : RPM_SUSPENDED };
	chip = (struct a6xx_gpu){0};
	gpu.sysprof_active = 1;
}

static void transitions(void)
{
	for (int i = 0; i <= 2; i++) {
		for (int j = 0; j <= 2; j++) {
			struct msm_context ctx = {0};
			reset(true);
			assert(!msm_context_set_sysprof(&ctx, &gpu, i));
			assert(!msm_context_set_sysprof(&ctx, &gpu, j));
			assert(ctx.sysprof == j && gpu.sysprof_active == 1 + !!j);
			assert(chip.gmu.status == !!j && refs == (j == 2));
			assert(pm.async == UPSTREAM * ((i == 2) + (j == 2)));
			close_file(&ctx, &gpu);
			assert(!refs && !pm.underflow && gpu.sysprof_active == 1);
			assert(chip.gmu.sets == !!(i || j) && chip.gmu.clears == chip.gmu.sets);
		}
	}
}

int main(void)
{
	struct msm_context ctx = {0};
	reset(false);
	close_file(&ctx, NULL);
	ctx = (struct msm_context){0};
	close_file(&ctx, &gpu);
	assert(!pm.sync && !refs && !chip.gmu.sets && !pm.underflow);

	// Interpose an unrelated close between the two sample_worker votes.
	reset(true);
	ctx = (struct msm_context){0};
	a6xx_gmu_sysprof_setup(&gpu, true);
	assert(chip.gmu.status && !refs);
	close_file(&ctx, &gpu);
	assert(chip.gmu.status == UPSTREAM && !pm.sync);
	a6xx_gmu_sysprof_setup(&gpu, false);
	assert(!chip.gmu.status && chip.gmu.clears == 1 && !refs);
	transitions();

	// No jobs or counter stream to run hw_init after a cold runtime resume.
	reset(false);
	ctx = (struct msm_context){0};
	assert(!msm_context_set_sysprof(&ctx, &gpu, 1));
	assert(pm.sync == UPSTREAM && pm.needs_init == UPSTREAM);
	assert(chip.gmu.sets == UPSTREAM && !refs);
	close_file(&ctx, &gpu);
	assert(!refs && !pm.underflow && !chip.gmu.status);

	// Both versions accept a level-2 request even on failed power-up.
	reset(false);
	pm.fail = true;
	ctx = (struct msm_context){0};
	assert(!msm_context_set_sysprof(&ctx, &gpu, 2));
	assert(pm.sync == 1 && refs == 1 && ctx.sysprof == 2 && !chip.gmu.sets);
	close_file(&ctx, &gpu);
	assert(!refs && !pm.underflow && gpu.sysprof_active == 1);

	// Disabled RPM is not ordinary idle: the conditional get returns -EINVAL,
	// not zero. Both versions still enter the callback and attempt an extra put.
	reset(false);
	pm.power.disable_depth = 1;
	ctx = (struct msm_context){0};
	assert(pm_runtime_get_if_active(&pm) == -EINVAL && !refs);
	assert(!msm_context_set_sysprof(&ctx, &gpu, 1));
	assert(chip.gmu.sets == 1 && pm.underflow == 1 && !refs);
	printf("sysprof %s: 9 transitions; sample vote on unrelated close=%d; "
	       "cold level-1 OOB before hw_init=%d; failed resume accepted; "
	       "disabled RPM extra put reproduced\n", UPSTREAM ? "bc6a4bde" : "daily",
	       UPSTREAM, UPSTREAM);
	return 0;
}
