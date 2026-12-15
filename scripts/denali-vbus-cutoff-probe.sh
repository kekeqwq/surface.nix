#!/bin/sh
# Denali USB-C VBUS cutoff gate-0 probe (supervised, single port, reversible).
#
# Carrier: gpio character device (/dev/gpiochipN). The running Denali kernel
# has CONFIG_GPIO_SYSFS off, so /sys/class/gpio export is NOT available here;
# the chardev helper scripts/denali-vbus-gpio-chardev.c (v1 gpio ioctl set,
# compiled against the locked kernel uapi headers) is the userspace carrier.
#
# Requires: root AND a tty. Refuses guessed chips/lines: --chip/--line must be
# given explicitly and confirmed against the helper's `info` output (line
# name/consumer) before the GO prompt.
#
# Usage:
#   sudo sh denali-vbus-cutoff-probe.sh --chip N --line M --off-level 0|1 \
#        [--hold SECONDS] [--port-label TEXT] [--helper BIN] [--log FILE] \
#        [--source C] [--uapi DIR]
#
# Capture the transcript for receipts operator-side, e.g.:
#   sudo sh denali-vbus-cutoff-probe.sh … 2>&1 | tee probe.log
#
# Sequence: info -> GO confirm -> read initial level -> drive off level with
# 5x readback -> hold with 5 s level logging -> restore initial level ->
# release. The helper restores the initial level on SIGINT/SIGTERM as well.
set -u

CHIP=""
LINE=""
OFF=""
HOLD=30
LABEL=""
HELPER=""
SRC=""
UAPI=""
LOG=""

die() { echo "error: $*" >&2; exit 1; }

# Pre-scan --log, then self-reexec under `tee` so the transcript lands in the
# receipt file while stdin (and thus the interactive GO prompt) stays on the
# operator's tty. Must run BEFORE the argument loop: the loop shifts $@ away.
_prev=""; for _a in "$@"; do
	if [ "$_prev" = "--log" ]; then LOG="$_a"; fi
	_prev="$_a"
done
if [ -n "$LOG" ] && [ -z "${VBUS_PROBE_TEE:-}" ]; then
	VBUS_PROBE_TEE=1
	export VBUS_PROBE_TEE
	exec sh "$0" "$@" 2>&1 | tee "$LOG"
fi

while [ $# -gt 0 ]; do
	case "$1" in
	--chip) CHIP="${2:-}"; shift 2 ;;
	--line) LINE="${2:-}"; shift 2 ;;
	--off-level) OFF="${2:-}"; shift 2 ;;
	--hold) HOLD="${2:-}"; shift 2 ;;
	--port-label) LABEL="${2:-}"; shift 2 ;;
	--helper) HELPER="${2:-}"; shift 2 ;;
	--log) LOG="${2:-}"; shift 2 ;;
	--source) SRC="${2:-}"; shift 2 ;;
	--uapi) UAPI="${2:-}"; shift 2 ;;
	*) die "unknown argument $1" ;;
	esac
done

[ "$(id -u)" = 0 ] || die "must run as root (gpiochar is root-only)"
# stdin must be a tty (interactive GO confirmation); stdout may legitimately be a
# pipe because the operator tees the transcript into a receipt file.
[ -t 0 ] || die "must run on a tty (attended test)"
[ -n "$CHIP" ] && [ -n "$LINE" ] || die "--chip and --line are required; no guessing"
case "$OFF" in 0|1) ;; *) die "--off-level must be 0 or 1" ;; esac
case "$CHIP$LINE" in *[!0-9]*) die "--chip/--line must be integers" ;; esac
case "$HOLD" in *[!0-9]*) die "--hold must be an integer" ;; esac

if [ -z "$HELPER" ]; then
	if [ -z "$SRC" ]; then
		# sudo sets HOME=/root; try script dir, then the usual repo locations.
		for _c in "$(dirname "$0")/denali-vbus-gpio-chardev.c" \
			  "$HOME/Repos/surface.nix/scripts/denali-vbus-gpio-chardev.c" \
			  /home/keke/Repos/surface.nix/scripts/denali-vbus-gpio-chardev.c; do
			[ -f "$_c" ] && { SRC="$_c"; break; }
		done
	fi
	[ -n "$UAPI" ] || UAPI=/nix/store/dmqxvw2yfmmmifb3352zbxwx0b5l7kxm-linux-v7.4-rc4-source/include/uapi
	[ -f "$SRC" ] || die "helper source not found: $SRC (pass --source)"
	[ -d "$UAPI" ] || die "uapi include dir not found: $UAPI (pass --uapi)"
	HELPER=$(mktemp /tmp/denali-vbus-gpio-chardev.XXXXXX)
	trap 'rm -f "$HELPER"' EXIT
	cc -Wall -Wextra -Wno-cpp -I"$UAPI" -o "$HELPER" "$SRC" || die "helper compile failed"
fi
[ -x "$HELPER" ] || die "helper not executable: $HELPER"

echo "port-label=${LABEL:-unset} chip=$CHIP line=$LINE off-level=$OFF hold=${HOLD}s"
echo "== line identity (confirm before GO) =="
"$HELPER" info "$CHIP" "$LINE" || die "info failed"

printf 'type GO to drive chip%s line%s to level %s: ' "$CHIP" "$LINE" "$OFF"
read -r ANSWER
[ "$ANSWER" = GO ] || die "aborted at confirm"

INIT=$("$HELPER" get "$CHIP" "$LINE") || die "initial read failed"
echo "initial: $INIT"

"$HELPER" drive "$CHIP" "$LINE" "$OFF" "$HOLD" || die "drive failed (helper restores on exit)"

echo "== probe complete; line released =="
exit 0