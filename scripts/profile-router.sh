#!/usr/bin/env bash
set -eu

label=${1:?Укажите имя измерения}
[[ $label =~ ^[a-zA-Z0-9_-]+$ ]]
p=${PERF_BIN:-/usr/lib/linux-tools-5.15.0-204/perf}
work=/root/cg
cd "$work"
umask 077
mkdir -p profiles
out=$work/profiles/$label
mkdir "$out"

pid=$(cat /var/run/shadowsocks-libev-tunnel/shadowsocks-libev-tunnel.pid)
[[ $pid =~ ^[0-9]+$ ]]
[[ $(readlink "/proc/$pid/exe") == /usr/bin/ss-tunnel ]]
cp "/proc/$pid/stat" "$out/proc-before"
stat_pid=
record_pid=
cleanup() {
    local child file
    for file in "$out/stat.child" "$out/record.child"; do
        if [[ -s $file ]]; then
            child=$(cat "$file")
            if [[ $child =~ ^[0-9]+$ ]]; then kill -TERM "$child" 2>/dev/null || :; fi
        fi
    done
    if [[ -n $stat_pid ]]; then wait "$stat_pid" || :; fi
    if [[ -n $record_pid ]]; then wait "$record_pid" || :; fi
}
trap cleanup EXIT
workload='echo "$$" >"$1"; exec sleep 99'
"$p" stat -x, -e task-clock,cycles,instructions,context-switches -p "$pid" -o "$out/stat.csv" --     /bin/bash -c "$workload" _ "$out/stat.child" </dev/null 2>"$out/stat.log" &
stat_pid=$!
"$p" record -q -e cycles:u -F 397 -B -N -p "$pid" -o "$out/perf.data" --     /bin/bash -c "$workload" _ "$out/record.child" </dev/null >"$out/record.log" 2>&1 &
record_pid=$!
for _ in {1..25}; do
    [[ -s $out/stat.child && -s $out/record.child ]] && break
    sleep 0.2
done
[[ -s $out/stat.child && -s $out/record.child ]]
kill -0 "$stat_pid" "$record_pid"

echo READY
read -r -t 92 ignored || :
cp "/proc/$pid/stat" "$out/proc-after"
cleanup
trap - EXIT
test -s "$out/stat.csv"
test -s "$out/perf.data"
timeout -k 3 18 "$p" report --stdio --percent-limit 0.35 -i "$out/perf.data" >"$out/report.txt" 2>"$out/report.log"
grep 'Samples: .* of event' "$out/report.txt"
grep -v '^#' "$out/stat.csv"
