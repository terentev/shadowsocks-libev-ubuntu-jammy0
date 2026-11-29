#!/usr/bin/env bash
set -Eeuo pipefail

version=${1:?Укажите v0, v1, … или original}
case $version in
    v[0-9]*) [[ $version =~ ^v[0-9]+$ ]] || exit 2 ;;
    original) ;;
    *) exit 2 ;;
esac

work=/root/cg
destination=/usr/bin/ss-tunnel
service=/etc/init.d/shadowsocks-libev-tunnel
pidfile=/var/run/shadowsocks-libev-tunnel/shadowsocks-libev-tunnel.pid
mkdir -p "$work"
cd "$work"
umask 077
exec 9>deploy.lock
flock -x -w 15 9

if [[ ! -f ss-tunnel-original ]]; then
    cp -p -- "$destination" ss-tunnel-original
fi
if [[ $version == original ]]; then
    candidate=$work/ss-tunnel-original
else
    candidate=/root/ss-tunnel/ss-tunnel-$version
fi
[[ -x $candidate ]]
readelf -h "$candidate" | grep 'AArch64'
if [[ $(stat -c %d "$work") != "$(stat -c %d /usr/bin)" ]]; then
    echo 'Для атомарной установки /root/cg и /usr/bin должны быть на одной файловой системе' >&2
    exit 1
fi

current_pid() {
    local p
    p=$(cat "$pidfile") && [[ $p =~ ^[0-9]+$ ]] &&
        [[ $(readlink "/proc/$p/exe") == "$destination" ]] &&
        printf '%s\n' "$p"
}

wait_ready() {
    local p
    for _ in {1..30}; do
        if p=$(current_pid 2>/dev/null); then
            sleep 0.5
            if [[ $(current_pid 2>/dev/null) == "$p" ]]; then
                printf 'PID %s\n' "$p"
                return 0
            fi
        fi
        sleep 0.2
    done
    return 1
}

old_pid=$(current_pid 2>/dev/null || true)
cp -p -- "$destination" ss-tunnel-previous
install -m 0755 -- "$candidate" ss-tunnel-next

restore() {
    echo 'Сбой установки. Восстанавливаю предыдущий бинарник.' >&2
    "$service" stop 9>&- || true
    rm -f -- "$pidfile"
    cp -p -- ss-tunnel-previous ss-tunnel-next
    mv -fT -- ss-tunnel-next "$destination"
    if "$service" start 9>&- && wait_ready; then
        echo 'Предыдущая версия запущена.' >&2
    else
        echo 'Автоматический запуск предыдущей версии не подтвердился.' >&2
    fi
}
trap 'echo "Ошибка на строке $LINENO" >&2; restore' ERR
"$service" stop 9>&-
if [[ -n $old_pid && -e /proc/$old_pid/exe ]]; then
    [[ $(readlink "/proc/$old_pid/exe") != "$destination" ]]
fi
rm -f -- "$pidfile"
mv -fT -- ss-tunnel-next "$destination"
"$service" start 9>&-
wait_ready
cmp -- "$candidate" "$destination"
trap - ERR
