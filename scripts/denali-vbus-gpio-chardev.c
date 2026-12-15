// SPDX-License-Identifier: GPL-2.0-only
/*
 * denali-vbus-gpio-chardev: /dev/gpiochipN carrier for the gate-0 probe.
 *
 * Why this exists: the running Denali kernel has CONFIG_GPIO_SYSFS off (no
 * /sys/class/gpio) and CONFIG_GPIO_CDEV_V1 off, so both the sysfs export
 * carrier and the v1 gpio ioctls are unavailable here. Only the v2 chardev
 * API (CONFIG_GPIO_CDEV=y) works; it is root-only, matching the probe's
 * sudo model.
 *
 * Uses the v2 ioctl set from include/uapi/linux/gpio.h (GPIO_V2_GET_LINEINFO,
 * GPIO_V2_GET_LINE, GPIO_V2_LINE_GET/SET_VALUES). Compile against the locked
 * kernel source uapi headers:
 *   cc -I<ksource>/include/uapi -o probe denali-vbus-gpio-chardev.c
 *
 * Modes:
 *   info  CHIP LINE            print line name/consumer/flags (no ownership)
 *   get   CHIP LINE            request as input, print level, release
 *   set   CHIP LINE LEVEL      request as output with LEVEL, readback, release
 *   drive CHIP LINE OFF HOLD   request output at current level, drive OFF with
 *                              5x readback, log level every 1 s for HOLD s,
 *                              restore current level, release. Restores on
 *                              SIGINT/SIGTERM as well.
 *
 * Safety notes:
 * - "get"/"set" release the handle on exit; a released output line returns to
 *   its pinctrl default. "drive" therefore reads the current level first,
 *   releases, and re-requests as output at that level; the float window
 *   between release and re-request is milliseconds and is inherent to any
 *   userspace carrier on this kernel.
 * - Never guess CHIP/LINE: confirm with "info" (name/consumer) first.
 */
#include <errno.h>
#include <fcntl.h>
#include <linux/gpio.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <time.h>
#include <unistd.h>

static volatile sig_atomic_t stop_requested;

static void on_signal(int sig)
{
	(void)sig;
	stop_requested = 1;
}

static int open_chip(int chip)
{
	char path[64];
	int fd;

	snprintf(path, sizeof(path), "/dev/gpiochip%d", chip);
	fd = open(path, O_RDONLY | O_CLOEXEC);
	if (fd < 0) {
		fprintf(stderr, "open %s: %s\n", path, strerror(errno));
		exit(2);
	}
	return fd;
}

/* Request one line; returns handle fd or -1. initial (if set) gets the level. */
static int request_line(int chipfd, int line, uint64_t flags, int has_value,
			int value, int *handle_fd, int *initial)
{
	struct gpio_v2_line_request req;
	struct gpio_v2_line_values lv;

	memset(&req, 0, sizeof(req));
	req.offsets[0] = (uint32_t)line;
	req.num_lines = 1;
	req.config.flags = flags;
	snprintf(req.consumer, sizeof(req.consumer), "denali-vbus-probe");
	if (has_value) {
		req.config.num_attrs = 1;
		req.config.attrs[0].attr.id = GPIO_V2_LINE_ATTR_ID_OUTPUT_VALUES;
		req.config.attrs[0].attr.values = value ? 1ULL : 0ULL;
		req.config.attrs[0].mask = 1ULL;
	}
	if (ioctl(chipfd, GPIO_V2_GET_LINE_IOCTL, &req) < 0) {
		fprintf(stderr, "GPIO_V2_GET_LINE_IOCTL: %s\n", strerror(errno));
		return -1;
	}
	*handle_fd = req.fd;
	if (initial) {
		memset(&lv, 0, sizeof(lv));
		lv.mask = 1ULL;
		if (ioctl(*handle_fd, GPIO_V2_LINE_GET_VALUES_IOCTL, &lv) < 0) {
			fprintf(stderr, "GET_VALUES: %s\n", strerror(errno));
			close(*handle_fd);
			return -1;
		}
		*initial = (lv.bits & 1ULL) ? 1 : 0;
	}
	return 0;
}

static int set_value(int handle_fd, int level)
{
	struct gpio_v2_line_values lv;

	memset(&lv, 0, sizeof(lv));
	lv.bits = level ? 1ULL : 0ULL;
	lv.mask = 1ULL;
	if (ioctl(handle_fd, GPIO_V2_LINE_SET_VALUES_IOCTL, &lv) < 0) {
		fprintf(stderr, "SET_VALUES: %s\n", strerror(errno));
		return -1;
	}
	return 0;
}

static int get_value(int handle_fd, int *value)
{
	struct gpio_v2_line_values lv;

	memset(&lv, 0, sizeof(lv));
	lv.mask = 1ULL;
	if (ioctl(handle_fd, GPIO_V2_LINE_GET_VALUES_IOCTL, &lv) < 0) {
		fprintf(stderr, "GET_VALUES: %s\n", strerror(errno));
		return -1;
	}
	*value = (lv.bits & 1ULL) ? 1 : 0;
	return 0;
}

static int cmd_info(int chip, int line)
{
	struct gpio_v2_line_info li;
	int fd;

	fd = open_chip(chip);
	memset(&li, 0, sizeof(li));
	li.offset = (uint32_t)line;
	if (ioctl(fd, GPIO_V2_GET_LINEINFO_IOCTL, &li) < 0) {
		fprintf(stderr, "GPIO_V2_GET_LINEINFO_IOCTL: %s\n", strerror(errno));
		close(fd);
		return 2;
	}
	printf("chip=%d line=%d name=%s consumer=%s flags=0x%llx\n", chip, line,
	       li.name, li.consumer, (unsigned long long)li.flags);
	close(fd);
	return 0;
}

static int cmd_get(int chip, int line)
{
	int fd, hfd = -1, value = -1, rc = 2;

	fd = open_chip(chip);
	if (request_line(fd, line, GPIO_V2_LINE_FLAG_INPUT, 0, 0, &hfd, &value) == 0) {
		printf("level=%d\n", value);
		rc = 0;
	}
	if (hfd >= 0)
		close(hfd);
	close(fd);
	return rc;
}

static int cmd_set(int chip, int line, int level)
{
	int fd, hfd = -1, readback = -1, rc = 2, i;

	fd = open_chip(chip);
	if (request_line(fd, line, GPIO_V2_LINE_FLAG_OUTPUT, 1, level, &hfd,
			 &readback) == 0) {
		for (i = 0; i < 5; i++) {
			if (readback == level)
				break;
			usleep(200000);
			if (get_value(hfd, &readback) < 0)
				break;
		}
		printf("level=%d readback=%d\n", level, readback);
		rc = (readback == level) ? 0 : 1;
	}
	if (hfd >= 0)
		close(hfd);
	close(fd);
	return rc;
}

static int cmd_drive(int chip, int line, int off_level, int hold_seconds)
{
	int fd, hfd = -1, current = -1, rc = 2, i;
	time_t deadline;

	signal(SIGINT, on_signal);
	signal(SIGTERM, on_signal);

	fd = open_chip(chip);
	/* read current level as input first */
	if (request_line(fd, line, GPIO_V2_LINE_FLAG_INPUT, 0, 0, &hfd, &current) < 0) {
		close(fd);
		return 2;
	}
	close(hfd);
	hfd = -1;
	printf("initial_level=%d\n", current);

	/* re-request as output at the current level */
	if (request_line(fd, line, GPIO_V2_LINE_FLAG_OUTPUT, 1, current, &hfd,
			 &current) < 0) {
		close(fd);
		return 2;
	}
	if (get_value(hfd, &current) < 0) {
		close(hfd);
		close(fd);
		return 2;
	}
	printf("driven_initial=%d\n", current);

	if (set_value(hfd, off_level) < 0)
		goto out;
	for (i = 0; i < 5; i++) {
		int rb = -1;

		if (get_value(hfd, &rb) < 0)
			goto out;
		printf("off_readback=%d attempt=%d\n", rb, i + 1);
		if (rb == off_level)
			break;
		usleep(200000);
	}
	if (i == 5) {
		fprintf(stderr, "off level did not converge\n");
		goto out;
	}

	deadline = time(NULL) + hold_seconds;
	while (time(NULL) < deadline && !stop_requested) {
		int rb = -1;

		sleep(1);
		if (get_value(hfd, &rb) == 0)
			printf("hold level=%d t=%ld\n", rb, (long)time(NULL));
	}

	/* restore */
	if (set_value(hfd, current) == 0) {
		int rb = -1;

		if (get_value(hfd, &rb) == 0) {
			printf("restored=%d readback=%d\n", current, rb);
			rc = (rb == current) ? 0 : 1;
		}
	}
out:
	if (hfd >= 0)
		close(hfd);
	close(fd);
	return rc;
}

int main(int argc, char **argv)
{
	if (argc < 4) {
		fprintf(stderr,
			"usage: %s info|get|set|drive CHIP LINE [LEVEL|OFF HOLD]\n",
			argv[0]);
		return 2;
	}
	if (!strcmp(argv[1], "info"))
		return cmd_info(atoi(argv[2]), atoi(argv[3]));
	if (!strcmp(argv[1], "get"))
		return cmd_get(atoi(argv[2]), atoi(argv[3]));
	if (!strcmp(argv[1], "set")) {
		if (argc < 5)
			return 2;
		return cmd_set(atoi(argv[2]), atoi(argv[3]), atoi(argv[4]));
	}
	if (!strcmp(argv[1], "drive")) {
		if (argc < 6)
			return 2;
		return cmd_drive(atoi(argv[2]), atoi(argv[3]), atoi(argv[4]),
				 atoi(argv[5]));
	}
	fprintf(stderr, "unknown mode %s\n", argv[1]);
	return 2;
}