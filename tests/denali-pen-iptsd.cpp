// SPDX-License-Identifier: GPL-2.0-or-later
// Feed synthetic HID reports to the patched iptsd runner, descriptor and DFT
// parsers and real daemon. Only the HID source and uinput sink are doubles.
#undef NDEBUG
#include <array>
#include <cassert>
#include <cmath>
#include <cstring>
#include <map>
#include <vector>
#include <core/linux/runner.hpp>
#include <linux/input-event-codes.h>

#define IPTSD_APPS_DAEMON_UINPUT_DEVICE_HPP
namespace iptsd::apps::daemon {
using State = std::map<int, int>;
static std::vector<State> events;
static int created, opened;
class UinputDevice {
	State state;
public:
	UinputDevice() { ++opened; }
	~UinputDevice() { --opened; }
	void set_name(const std::string &name) { assert(name == "Stylus"); }
	void set_vendor(int v) { assert(v == 0x045e); }
	void set_product(int p) { assert(p == 0x0c83); }
	void set_evbit(int) {}
	void set_propbit(int) {}
	void set_keybit(int) {}
	void set_absinfo(int, int, int, int) {}
	void create() { ++created; }
	void emit(int type, int code, int value)
	{
		if (type == EV_SYN) {
			assert(code == SYN_REPORT);
			events.push_back(state);
		} else {
			assert(type == EV_KEY || type == EV_ABS);
			state[code] = value;
		}
	}
};
} // namespace iptsd::apps::daemon
#include <apps/daemon/daemon.hpp>

using namespace iptsd;
using namespace iptsd::apps::daemon;
using Bytes = std::vector<u8>;
namespace dft = ipts::protocol::dft;
static std::vector<int> modes;

// Same widths as the bridge, not a captured descriptor or a pen recording.
static Bytes test_descriptor()
{
	Bytes b = {
		0x05, 0x0d, 0x09, 4, 0xa1, 1,                 // touchscreen
		0x06, 0, 0xff, 0x09, 0xc8, 0x85, 5, 0x75, 8, 0x95, 1, 0xb1, 2,
		0x05, 0x0d, 0x09, 0x63, 0x85, 6, 0x95, 119, 0xb1, 2,
	};
	for (u8 id : std::array<u8, 4> { 11, 12, 13, 26 })
		b.insert(b.end(), { 0x85, id, 0x09, 0x56, 0x95, 2, 0x81, 2,
		                    0x09, 0x61, 0x96, 0xfb, 0x10, 0x81, 2 });
	b.push_back(0xc0);
	return b;
}

template<class T> static void append(Bytes &b, const T &value)
{
	auto p = reinterpret_cast<const u8 *>(&value);
	b.insert(b.end(), p, p + sizeof(value));
}

static Bytes window(u8 id, dft::Type type, int signal, u32 group = 1)
{
	dft::Metadata meta {};
	meta.group_counter = group;
	meta.data_type = type;
	dft::Window header {};
	header.data_type = type;
	header.num_rows = type == dft::Type::Pressure ? 6 : 2;
	Bytes b { id, 0, 0, 0, 0, 0, 0, 0, 0xff, 0, 0x5f, 0, 16, 0 };
	append(b, meta);
	auto size = static_cast<u16>(sizeof(header) + 2U * header.num_rows * sizeof(dft::Row));
	b.insert(b.end(), { 0x5c, 0 });
	append(b, size);
	append(b, header);
	for (int axis = 0; axis < 2; ++axis) {
		for (int n = 0; n < header.num_rows; ++n) {
			dft::Row row {};
			row.first = static_cast<i8>(axis ? 18 : 12 + n);
			if (signal && (type != dft::Type::Pressure || n == 2)) {
				row.magnitude = 20000;
				row.real[3] = row.real[5] = static_cast<i16>(signal * 100);
				row.real[4] = static_cast<i16>(signal * 300);
			}
			append(b, row);
		}
	}
	auto frame = static_cast<u32>(b.size() - 3);
	std::memcpy(b.data() + 3, &frame, 4);
	return b;
}

class G6 : public hid::Device {
	Bytes desc = test_descriptor();
	std::vector<Bytes> packets {
		window(11, dft::Type::Position, 1),
		window(12, dft::Type::Button, -1, 2), // stale group, ignored
		window(11, dft::Type::Position, 1),
		window(12, dft::Type::Button, -1),
		window(13, dft::Type::Pressure, 1),
		window(26, dft::Type::Position, 1),
		window(12, dft::Type::Button, 1),
		window(11, dft::Type::Position, 1), // lift on tool change
		window(11, dft::Type::Position, 1),
		window(11, dft::Type::Position, 0), // no proximity
	};
	usize index = 0;
public:
	explicit G6(const std::filesystem::path &) {}
	u16 vendor() override { return 0x045e; }
	u16 product() override { return 0x0c83; }
	std::string_view name() override { return "synthetic G6"; }
	gsl::span<u8> raw_descriptor() override { return desc; }
	void get_feature(gsl::span<u8> report) override
	{
		assert(report.size() == 120 && report[0] == 6);
		Bytes reply { 6, 119, 0, 0, 0, 0, 0, 0, 112, 0, 0, 0, 0, 2, 1 };
		ipts::protocol::metadata::Frame frame {};
		frame.dimensions = { 46, 68, 27389, 18259 };
		frame.transform.xx = frame.transform.yy = 1;
		append(reply, frame);
		assert(reply.size() == report.size());
		std::copy(reply.begin(), reply.end(), report.begin());
	}
	void set_feature(gsl::span<u8> report) override
	{
		assert(report.size() == 2 && report[0] == 5);
		modes.push_back(report[1]);
	}
	usize read(gsl::span<u8> buf) override
	{
		assert(buf.size() == 4350); // report ID + 2 scan bytes + 4347 data bytes
		if (index == packets.size())
			throw common::Error<core::linux::device::Error::EndOfData> {};
		auto &packet = packets[index++];
		if (packet[0] == 26)
			packet.resize(4350);
		std::copy(packet.begin(), packet.end(), buf.begin());
		return packet.size();
	}
};

static void reject(core::Config cfg, core::DeviceInfo info)
{
	try {
		Daemon wrong(cfg, info);
		assert(false);
	} catch (const std::runtime_error &e) {
		assert(std::string(e.what()).find("Denali pen requires") != std::string::npos);
	}
	assert(!created && !opened);
}

int main()
{
	static_assert(common::buildopts::ForceAccessChecks);
	core::Config cfg {};
	cfg.width = 27.389;
	cfg.height = 18.259;
	core::DeviceInfo info { 0x045e, 0x0c83, ipts::Device::Type::Touchscreen, ipts::Metadata { 46, 68 } };
	reject(cfg, info); // missing configuration must not create a second finger device
	cfg.touchscreen_disable = cfg.touchpad_disable = true;
	cfg.stylus_disable = true;
	reject(cfg, info);
	cfg.stylus_disable = false;
	info.product = 0x0c80;
	reject(cfg, info);
	info.product = 0x0c83;
	info.meta->rows = 68;
	reject(cfg, info);
	info.meta.reset();
	reject(cfg, info);
	{
		core::linux::Runner<Daemon, G6> daemon("unused");
		assert(created == 1 && opened == 1);
		assert(!daemon.run()); // synthetic end of data, not a user stop
	}
	assert(!opened && modes == std::vector<int>({ 1, 0 }));
	assert(events.size() == 6);
	const auto &hover = events[0];
	assert(hover.at(BTN_TOOL_PEN) && !hover.at(BTN_TOUCH));
	assert(hover.at(ABS_X) == std::round(9600.0 * 16 / 67));
	assert(hover.at(ABS_Y) == std::round(7200.0 * 22 / 45));
	// Secondary transmitter is one column to the right, no row offset.
	const auto tilt = std::round(std::asin(27.389 / 67 / 0.6) * 18000 / M_PI);
	assert(hover.at(ABS_TILT_X) == tilt && !hover.at(ABS_TILT_Y));
	assert(!events[1].at(BTN_STYLUS));
	assert(events[2].at(BTN_TOUCH) && events[2].at(BTN_STYLUS));
	assert(events[2].at(ABS_PRESSURE) == std::round(0.6 * 4096));
	assert(!events[3].at(BTN_TOOL_PEN) && !events[3].at(BTN_TOOL_RUBBER));
	assert(events[4].at(BTN_TOOL_RUBBER) && !events[4].at(BTN_TOOL_PEN));
	assert(!events[5].at(BTN_TOOL_RUBBER) && !events[5].at(BTN_TOUCH));
	puts("G6 synthetic DFT: pen-only gate, hover, X/Y, tilt, pressure, button, eraser and lift OK");
}
