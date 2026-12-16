// SPDX-License-Identifier: GPL-2.0-only
/* The actual PS883x driver runs between synthetic Type-C and hardware APIs. */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define BIT(n) (1U << (n))
#define fallthrough __attribute__((fallthrough))
#define IS_ERR(p) (!(p))
#define PTR_ERR(p) (-ENODEV)
#define dev_err(d, ...) ((void)(d))
#define dev_warn dev_err
#define dev_info dev_err
#define dev_err_probe(d, rc, ...) (rc)
#define guard(t) (void)
#define mutex_init(lock) ((void)0)
#define mutex_lock(lock) ((void)0)
#define mutex_unlock(lock) ((void)0)
#define dev_fwnode(d) (d)
#define devm_kzalloc_obj(d, obj) (allocated = calloc(1, sizeof(obj)))
#define devm_regmap_init_i2c(c, cfg) ((void)(cfg), &map)
#define devm_gpiod_get(d, id, flags) (&gpio)
#define devm_clk_get(d, name) (&xo)
#define drm_aux_bridge_register(d) 0
#define typec_switch_get(d) (&sw)
#define typec_mux_get(d) (&mux)
#define typec_switch_put(p) assert((p) == &sw)
#define typec_mux_put(p) assert((p) == &mux)
#define typec_switch_get_drvdata(p) ((p)->drvdata)
#define typec_retimer_get_drvdata(p) ((p)->drvdata)
#define i2c_set_clientdata(c, p) ((c)->data = (p))
#define i2c_get_clientdata(c) ((c)->data)

struct mutex { int unused; };
struct device { const char *of_node; };
struct i2c_client { struct device dev; void *data; };
struct regmap_config { int max_register, reg_bits, val_bits; };
struct regmap { int unused; } map;
struct clk { int unused; } xo;
struct gpio_desc { int unused; } gpio;
struct regulator { const char *name; } supplies[] = {
	{"vdd33"}, {"vdd33-cap"}, {"vdd"}, {"vddar"}, {"vddat"}, {"vddio"},
};
struct typec_switch { int unused; } sw;
struct typec_mux { int unused; } mux;
struct typec_switch_dev { void *drvdata; } sw_dev;
struct typec_retimer { void *drvdata; } rtmr;
struct typec_altmode { unsigned int svid; };
struct typec_retimer_state { unsigned long mode; struct typec_altmode *alt; void *data; };
struct typec_mux_state { unsigned long mode; struct typec_altmode *alt; void *data; };
enum typec_orientation { TYPEC_ORIENTATION_NONE, TYPEC_ORIENTATION_NORMAL, TYPEC_ORIENTATION_REVERSE };
enum { TYPEC_STATE_SAFE, TYPEC_STATE_USB, TYPEC_MODE_USB2, TYPEC_MODE_USB3, TYPEC_MODE_USB4 };
enum { TYPEC_DP_STATE_C = 4, TYPEC_DP_STATE_D, TYPEC_DP_STATE_E, TYPEC_DP_STATE_F };
struct typec_switch_desc {
	void *drvdata, *fwnode;
	int (*set)(struct typec_switch_dev *, enum typec_orientation);
};
struct typec_retimer_desc {
	void *drvdata, *fwnode;
	int (*set)(struct typec_retimer *, struct typec_retimer_state *);
};
/* USB4 is rejected on X1E before any EUDO access. No TBT/USB4 payload tests. */
struct typec_thunderbolt_data { unsigned int cable_mode, enter_vdo; };
struct enter_usb_data { unsigned int eudo; };
#define USB_TYPEC_DP_SID 0xff01
#define USB_TYPEC_TBT_SID 0x8087
#define TBT_CABLE_ACTIVE_PASSIVE 1
#define TBT_ENTER_MODE_UNI_DIR_LSRX 1
#define FIELD_GET(mask, value) (value)
#define EUDO_CABLE_TYPE_PASSIVE 0

static void *allocated;
static struct i2c_client client;
static struct {
	bool oled, x1e, firmware, clock, reset;
	int fail_rail, fail_write, fail_gpio, fail_read, fail_register;
	bool fail_xo, fail_switch, fail_mux, fail_orientation, fail_presence;
	int rails, unbalanced, writes, gpio_calls, mux_calls;
	int reg[3];
	char log[256];
	size_t n;
} io;

static void record(char c)
{
	assert(io.n + 1 < sizeof(io.log));
	io.log[io.n++] = c;
	io.log[io.n] = '\0';
}

static void expect(const char *s)
{
	if (strcmp(s, io.log)) {
		fprintf(stderr, "stage %d: expected %s, got %s\n", STAGE, s, io.log);
		abort();
	}
	io.n = io.writes = 0;
	io.log[0] = '\0';
}

static bool of_machine_is_compatible(const char *name)
{
	return (io.oled && !strcmp(name, "microsoft,denali-oled")) ||
	       (io.x1e && !strcmp(name, "qcom,x1e80100"));
}
#define of_device_is_compatible(node, name) (!strcmp(node, name))

static struct regulator *devm_regulator_get(struct device *d, const char *name)
{
	for (int i = 0; i < 6; i++)
		if (!strcmp(name, supplies[i].name))
			return &supplies[i];
	abort();
}

static int regulator_enable(struct regulator *r)
{
	assert(io.rails < 6 && r == &supplies[io.rails]);
	if (io.fail_rail == io.rails + 1)
		return -EIO;
	record('a' + io.rails++);
	return 0;
}

static int regulator_disable(struct regulator *r)
{
	if (!io.rails) {
		io.unbalanced++;
		return -EIO;
	}
	assert(r == &supplies[--io.rails]);
	record('A' + io.rails);
	return 0;
}

static int clk_prepare_enable(struct clk *c)
{
	assert(c == &xo && !io.clock && io.rails == 6);
	record('+');
	if (io.fail_xo)
		return -EIO;
	io.clock = true;
	return 0;
}

static void clk_disable_unprepare(struct clk *c)
{
	assert(c == &xo && io.clock);
	record('-');
	io.clock = false;
}

static int reset_line(struct gpio_desc *g, int value, bool direction)
{
	assert(g == &gpio);
	record(direction ? (value ? 'H' : 'L') : (value ? 'R' : 'r'));
	if (++io.gpio_calls == io.fail_gpio)
		return -EIO;
	if (!value)
		assert(io.clock && io.rails == 6);
	io.reset = value;
	return 0;
}
#define gpiod_direction_output(g, value) reset_line(g, value, true)
#define gpiod_set_value(g, value) reset_line(g, value, false)

static void usleep_range(unsigned int low, unsigned int high)
{
	assert(low == 4000 && (high == 10000 || high == 14000));
	record(high == 10000 ? ':' : 'p');
}
static void msleep(unsigned int ms)
{
	assert(ms == 20 || ms == 60);
	record(ms == 20 ? 'v' : 'i');
}
static void fsleep(unsigned int us)
{
	assert(us == 10000 || us == 30000);
	record(us == 10000 ? 'z' : 's');
}

static int regmap_test_bits(struct regmap *m, int reg, int mask)
{
	assert(m == &map && !reg && mask == 1 && io.clock && io.rails == 6);
	return io.fail_presence ? -EIO : io.firmware;
}
static int regmap_read(struct regmap *m, int reg, unsigned int *data)
{
	assert(m == &map && !reg && io.clock && io.rails == 6);
	*data = 0;
	return io.fail_read;
}
static int regmap_write(struct regmap *m, unsigned int reg, int data)
{
	assert(m == &map && reg < 3 && io.clock && io.rails == 6);
	if (io.reset && io.fail_gpio)
		return -ENXIO; /* Model a chip held in reset after failed deassert. */
	assert(!io.reset);
	assert(reg == (unsigned int)io.writes % 3);
	record('0' + reg);
	if (++io.writes == io.fail_write)
		return -EIO;
	if (STAGE && io.n >= 3 && io.writes <= 3 && strstr(io.log, "vri"))
		assert(!data);
	io.reg[reg] = data;
	return 0;
}
static int regmap_assign_bits(struct regmap *m, int reg, int mask, bool on)
{
	assert(m == &map && !reg && mask == 2 && io.clock && !io.reset && io.rails == 6);
	if (io.fail_orientation)
		return -EIO;
	io.reg[0] = (io.reg[0] & ~mask) | (on ? mask : 0);
	record('o');
	return 0;
}

static struct typec_switch_dev *typec_switch_register(struct device *dev, struct typec_switch_desc *desc)
{
	assert(desc->set && !sw_dev.drvdata);
	if (io.fail_register == 1)
		return NULL;
	sw_dev.drvdata = desc->drvdata;
	return &sw_dev;
}
static struct typec_retimer *typec_retimer_register(struct device *dev, struct typec_retimer_desc *desc)
{
	assert(desc->set && !rtmr.drvdata);
	if (io.fail_register == 2)
		return NULL;
	rtmr.drvdata = desc->drvdata;
	return &rtmr;
}
static void typec_switch_unregister(struct typec_switch_dev *s)
{
	assert(s == &sw_dev && s->drvdata && !rtmr.drvdata);
	s->drvdata = NULL;
}
static void typec_retimer_unregister(struct typec_retimer *r)
{
	assert(r == &rtmr && r->drvdata);
	r->drvdata = NULL;
}
static int typec_switch_set(struct typec_switch *s, enum typec_orientation value)
{
	return io.fail_switch ? -EIO : 0;
}
static int typec_mux_set(struct typec_mux *m, struct typec_mux_state *state)
{
	io.mux_calls++;
	return io.fail_mux ? -EIO : 0;
}

#include "driver.inc"

static int mode(int value, bool dp)
{
	struct typec_altmode alt = { .svid = USB_TYPEC_DP_SID };
	struct typec_retimer_state state = { .mode = value, .alt = dp ? &alt : NULL };
	return ps883x_retimer_set(&rtmr, &state);
}

static void init(void)
{
	assert(!allocated && !io.rails && !io.clock && !sw_dev.drvdata && !rtmr.drvdata);
	memset(&io, 0, sizeof(io));
	io.oled = io.x1e = true;
	client = (struct i2c_client){ .dev.of_node = "parade,ps8830" };
}

static void finish(bool unbalanced)
{
	if (client.data)
		ps883x_retimer_remove(&client);
	assert(io.unbalanced == (unbalanced ? 6 : 0));
	assert(!io.clock && !io.rails && !sw_dev.drvdata && !rtmr.drvdata);
	free(allocated);
	allocated = NULL;
}

static void lifecycle(void)
{
	init();
	assert(!ps883x_retimer_probe(&client));
	expect(!STAGE ? "ab:cdef+HpriRFEDCBA" : STAGE < 3 ? "ab:cdef+HvriRFEDCBA" : "ab:cdef+HvriR-FEDCBA");
	for (int i = 0; i < 100; i++) {
		bool reverse = i % 2;
		assert(io.reset && io.clock == (STAGE != 3) && !io.rails);
		assert(!mode(TYPEC_STATE_SAFE, false));
		assert(!ps883x_sw_set(&sw_dev, reverse ? TYPEC_ORIENTATION_REVERSE : TYPEC_ORIENTATION_NORMAL));
		expect("");
		assert(!mode(TYPEC_STATE_USB, false));
		expect(!STAGE ? "ab:cdefri012s" : STAGE < 3 ? "ab:cdefvri012z012s" : "ab:cdef+vri012z012s");
		assert(io.reg[0] == (reverse ? 0x23 : 0x21) && !io.reg[1] && !io.reg[2]);
		assert(mode(TYPEC_MODE_USB4, false) == -EOPNOTSUPP);
		assert(!mode(TYPEC_STATE_SAFE, false)); /* transient SAFE */
		expect("012s");
		assert(io.clock && !io.reset && io.reg[0] == (reverse ? 3 : 1));
		for (int pin = TYPEC_DP_STATE_C; pin <= TYPEC_DP_STATE_F; pin++) {
			assert(!mode(pin, true));
			assert(io.reg[0] == (reverse ? 3 : 1) + ((pin == TYPEC_DP_STATE_D || pin == TYPEC_DP_STATE_F) ? 32 : 0));
			assert(io.reg[1] == (pin == TYPEC_DP_STATE_E ? 0x81 : 0x87));
			expect("012s");
		}
		assert(!ps883x_sw_set(&sw_dev, TYPEC_ORIENTATION_NONE));
		expect("o"); /* orientation alone isn't a power transition */
		assert(!mode(i % 3 ? TYPEC_STATE_SAFE : TYPEC_MODE_USB2, false));
		expect(STAGE == 3 ? "R-FEDCBA" : "RFEDCBA");
	}
	finish(STAGE < 2);
}

static void handoff(void)
{
	init();
	io.firmware = true;
	assert(!ps883x_retimer_probe(&client));
	expect(STAGE < 2 ? "ab:cdef+LRFEDCBA" : "ab:cdef+L");
	assert(io.clock && io.reset == (STAGE < 2));
	assert(!mode(TYPEC_MODE_USB3, false));
	if (STAGE >= 2)
		expect("012s");
	finish(false);

	/* An unreadable connection bit is NOT a positive firmware handoff. */
	init();
	io.firmware = io.fail_presence = true;
	assert(!ps883x_retimer_probe(&client));
	assert(io.reset && !io.rails && io.clock == (STAGE != 3));
	finish(STAGE < 2);

	for (int fail = 1; fail <= 2; fail++) {
		init();
		io.firmware = true;
		io.fail_register = fail;
		assert(ps883x_retimer_probe(&client) == -ENODEV && !client.data);
		finish(STAGE < 2);
	}
}

static void faults(void)
{
	for (int f = 1; f <= 10; f++) {
		init();
		io.fail_rail = f <= 6 ? f : 0;
		io.fail_xo = f == 7;
		io.fail_read = f == 8 ? -ENXIO : 0;
		io.fail_register = f > 8 ? f - 8 : 0;
		assert(ps883x_retimer_probe(&client) == (f > 8 ? -ENODEV : -EIO));
		assert(!client.data);
		finish(f > 8 && STAGE < 2);
	}
	for (int f = 1; f <= 7; f++) {
		init();
		assert(!ps883x_retimer_probe(&client));
		io.fail_rail = f <= 6 ? f : 0;
		io.fail_xo = f == 7;
		if (f < 7 || STAGE == 3) {
			assert(mode(TYPEC_STATE_USB, false) == -EIO);
			assert(io.reset && !io.rails && !io.writes && !io.mux_calls && io.clock == (STAGE != 3));
		}
		io.fail_xo = false;
		io.fail_rail = 0;
		assert(!mode(TYPEC_STATE_USB, false));
		finish(false);
	}
	for (int w = 1; w <= (STAGE ? 6 : 3); w++) {
		init();
		assert(!ps883x_retimer_probe(&client));
		io.fail_write = w;
		assert(mode(TYPEC_MODE_USB3, false) == -EIO && !io.mux_calls);
		/* Only a failed initial clear forces reset, not a failed final write. */
		bool cleared = STAGE && w <= 3;
		assert(io.reset == cleared && io.clock == !(cleared && STAGE == 3));
		assert(io.rails == (cleared ? 0 : 6));
		finish(cleared && STAGE < 2);
	}
	init();
	assert(!ps883x_retimer_probe(&client));
	io.fail_switch = io.fail_mux = true;
	assert(ps883x_sw_set(&sw_dev, TYPEC_ORIENTATION_NORMAL) == -EIO);
	assert(mode(TYPEC_STATE_USB, false) == -EIO && io.mux_calls == 1);
	assert(io.clock && io.rails == 6);
	io.fail_switch = false;
	io.fail_orientation = true;
	assert(ps883x_sw_set(&sw_dev, TYPEC_ORIENTATION_REVERSE) == -EIO);
	assert(io.clock && io.rails == 6);
	finish(false);
}

static void gpio_faults(void)
{
	/* All three additional cases start with the idle experiment eligible. */
	for (int f = 0; f < 3; f++) {
		init();
		io.firmware = f == 0;
		io.fail_gpio = f == 0 ? 1 : f + 3; /* handoff, runtime release, runtime assert */
		assert(!ps883x_retimer_probe(&client));
		int rc = mode(TYPEC_STATE_USB, false);
		assert(rc == (f == 1 ? -ENXIO : 0));
		assert(!mode(TYPEC_MODE_USB2, false));
		assert(io.clock && !io.rails);
		io.fail_gpio = 0;
		assert(!mode(TYPEC_STATE_USB, false));
		assert(!mode(TYPEC_MODE_USB2, false));
		assert(io.clock && !io.rails);
		finish(STAGE < 2);
	}
}

static void scope(void)
{
	for (int f = 0; f < 6; f++) {
		init();
		if (!f)
			io.oled = false;
		else if (f == 1)
			io.x1e = false;
		else if (f == 2)
			client.dev.of_node = "parade,other";
		else
			io.fail_gpio = f - 2;
		assert(!ps883x_retimer_probe(&client));
		assert(io.clock && !io.rails);
		/* The clock experiment cannot fix upstream's ignored GPIO errors. */
		io.fail_gpio = 0;
		assert(!mode(TYPEC_STATE_USB, false));
		assert(!mode(TYPEC_MODE_USB2, false));
		assert(io.clock && !io.rails);
		finish(STAGE < 2);
	}
}

int main(void)
{
	lifecycle();
	handoff();
	faults();
	gpio_faults();
	scope();
	printf("PS883x stage %d: 100 transitions, cold/warm paths, handoff, faults, scope OK\n", STAGE);
	return 0;
}
