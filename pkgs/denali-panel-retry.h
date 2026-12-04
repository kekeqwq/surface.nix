/* SPDX-License-Identifier: GPL-2.0-only */
/* Caller serializes transitions and any queue decision with panel_lock. */
struct denali_panel_retry {
	bool enabled;
	bool pending;
	bool paused;
};

static inline bool denali_panel_event(struct denali_panel_retry *g, bool enabled)
{
	bool rising = enabled && !g->enabled;

	g->enabled = enabled;
	return rising && g->pending && !g->paused;
}

static inline void denali_panel_pause(struct denali_panel_retry *g, bool paused)
{
	g->pending = false;
	g->paused = paused;
}

/* Called only with an existing, non-fatal retry still in budget. */
static inline bool denali_panel_retry_now(struct denali_panel_retry *g, bool eligible)
{
	g->pending = eligible && !g->paused;
	return !g->paused && (!g->pending || g->enabled);
}

/* Recheck the display at work dispatch, not just at queue time. */
static inline bool denali_panel_begin(struct denali_panel_retry *g)
{
	if (g->paused || (g->pending && !g->enabled))
		return false;
	g->pending = false;
	return true;
}
