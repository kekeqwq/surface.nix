#!/bin/sh
# Read-only GPIO line ledger via the gpio chardev helper's info mode.
# GPIO_GET_LINEINFO takes no ownership: it cannot change line state.
# Output: one line per queried (chip,line); errors are kept as-is so
# out-of-range lines are visible as gaps.
set -u
H=/tmp/denali-vbus-gpio-chardev
[ -x "$H" ] || { echo "helper missing: $H (compile scripts/denali-vbus-gpio-chardev.c first)" >&2; exit 2; }
echo "== ledger $(date -u) =="
for chip in 0 1 2 3 4 5 6 7 8 9 10 11 12 13; do
	case "$chip" in
	9) max=200 ;;
	*) max=64 ;;
	esac
	line=0
	while [ "$line" -lt "$max" ]; do
		"$H" info "$chip" "$line" 2>&1 | sed "s/^/chip$chip /"
		line=$((line + 1))
	done
done
echo "== done =="