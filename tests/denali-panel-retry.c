/* Compile with -include stdbool.h -include pkgs/denali-panel-retry.h. */
#include <assert.h>

int main(void)
{
	struct denali_panel_retry g = {0};
	/* Cold attach and unrelated recoverable errors still run with OLED off. */
	assert(denali_panel_begin(&g));
	assert(denali_panel_retry_now(&g, false));
	assert(denali_panel_begin(&g));
	/* No timer work while closed. Blanking alone never queues work. */
	assert(!denali_panel_retry_now(&g, true));
	assert(!denali_panel_begin(&g));
	assert(!denali_panel_event(&g, false));
	assert(denali_panel_event(&g, true));
	assert(!denali_panel_event(&g, true));
	/* Display blanked again between queue and dispatch: retain that retry. */
	assert(!denali_panel_event(&g, false));
	assert(!denali_panel_begin(&g));
	assert(denali_panel_event(&g, true));
	assert(denali_panel_begin(&g));
	assert(!g.pending);
	assert(!denali_panel_event(&g, false));
	assert(!denali_panel_event(&g, true));
	/* Enable wins the race with the A1 timeout: use normal retry delay. */
	assert(denali_panel_retry_now(&g, true));
	assert(denali_panel_begin(&g));
	/* Suspend/remove cancel a waiting retry; no work leaks into a new epoch. */
	assert(!denali_panel_event(&g, false));
	assert(!denali_panel_retry_now(&g, true));
	denali_panel_pause(&g, true);
	assert(!denali_panel_event(&g, true));
	assert(!denali_panel_retry_now(&g, true));
	assert(!denali_panel_begin(&g));
	denali_panel_pause(&g, false);
	assert(!g.pending && denali_panel_begin(&g));
	return 0;
}
