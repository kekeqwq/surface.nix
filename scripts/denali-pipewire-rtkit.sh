# Run once per PipeWire service start, never after a watchdog demotion.
set -euo pipefail
pid=${1:?PipeWire main PID required}
[[ $pid =~ ^[1-9][0-9]*$ && $(<"/proc/$pid/comm") == pipewire ]]
service=org.freedesktop.RealtimeKit1
object=/org/freedesktop/RealtimeKit1
for _ in {1..30}; do
    tid=$(ps -L -p "$pid" -o tid=,comm= | awk '$2=="data-loop.0" {print $1}')
    if [[ $tid =~ ^[1-9][0-9]*$ ]]; then break; fi
    sleep 0.1
done
[[ $tid =~ ^[1-9][0-9]*$ ]]
thread_policy() { ps -L -p "$pid" -o tid=,cls= | awk -v tid="$tid" '$1==tid {print $2}'; }
# Give module-rt's own, asynchronous acquisition a chance to finish.
sleep 1
case $(thread_policy) in
    RR|FF) echo 'PipeWire data-loop already realtime'; exit 0 ;;
    TS) ;;
    *) echo 'PipeWire data-loop unknown scheduling policy; leaving unchanged' >&2; exit 1 ;;
esac
# Only this data loop, only after PipeWire has installed RTKit's finite
# realtime budget, and never above the daemon's published priority limit.
read -r t limit < <(busctl --system --timeout=2 get-property "$service" "$object" "$service" RTTimeUSecMax)
[[ $t == x && $limit =~ ^[1-9][0-9]*$ ]]
awk -v max="$limit" '$1=="Max" && $2=="realtime" && $3=="timeout" &&
  $4 ~ /^[0-9]+$/ && $5 ~ /^[0-9]+$/ && $4>0 && $4<=$5 && $5<=max {ok=1}
  END {exit !ok}' "/proc/$pid/limits"
read -r t priority < <(busctl --system --timeout=2 get-property "$service" "$object" "$service" MaxRealtimePriority)
[[ $t == i && $priority =~ ^[1-9][0-9]*$ ]]
if (( priority > 20 )); then priority=20; fi
[[ $(<"/proc/$pid/task/$tid/comm") == data-loop.0 ]]
busctl --system --timeout=2 call "$service" "$object" "$service" MakeThreadRealtimeWithPID ttu "$pid" "$tid" "$priority"
[[ $(thread_policy) == RR ]]
printf 'RTKit verified PipeWire data-loop.0 TID %s at RR priority %s\n' "$tid" "$priority"
