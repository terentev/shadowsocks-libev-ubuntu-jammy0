#!/usr/bin/env bash
set -eu
label=${1:?Укажите имя измерения}
[[ $label =~ ^[a-zA-Z0-9_-]+$ ]]
umask 077
cd "$HOME/cg"
mkdir -p speedtest
test ! -e "speedtest/$label.json"

coproc ROUTER { ssh -o BatchMode=yes asus "chroot /opt/ubuntu /bin/bash /root/cg/profile-router.sh $label"; }
monitor_pid=$ROUTER_PID
exec 3<&"${ROUTER[0]}" 4>&"${ROUTER[1]}"
if ! read -r -t 25 ready <&3 || [[ $ready != READY ]]; then
    cat <&3 || true
    exit 1
fi

status=0
timeout 85 speedtest -s 44898 --format=json >"speedtest/$label.json" || status=$?
printf 'done\n' >&4 || true
exec 4>&-
cat <&3
exec 3<&-
wait "$monitor_pid"
[[ $status == 0 ]]
jq -e '.type == "result" and .server.id == 44898 and .download.bytes > 0 and .upload.bytes > 0' "speedtest/$label.json" >/dev/null
jq '{download_mbps: (.download.bandwidth*8/1000000), upload_mbps: (.upload.bandwidth*8/1000000), ping_ms: .ping.latency, down_bytes: .download.bytes, up_bytes: .upload.bytes}' "speedtest/$label.json"
