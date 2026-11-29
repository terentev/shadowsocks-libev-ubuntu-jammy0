# ss-tunnel для Ubuntu Ports 22.04 Jammy ARM64

Основа — Shadowsocks C / shadowsocks-libev [v3.3.6](https://github.com/shadowsocks/shadowsocks-c/releases/tag/v3.3.6), коммит `c5e8788013a37afe54ea1c2b7c03395cccc663cf`. В корне репозитория размещены исходники этого релиза, в `patches/` — изменения отдельных сборок, в `versions/` — ELF-файлы AArch64. Установленный на ASUS сервис использует `chacha20-ietf` в режиме `udp_only`.

## Сборка на ASUS

На компьютере `evg`:

```sh
ssh asus
ubuntu enter
cd
```

Внутри chroot запустите:

```sh
. /etc/os-release
printf '%s\n' "$VERSION_CODENAME"
dpkg --print-architecture
```

Ожидаются `jammy` и `arm64`. Для сборки нужны пакеты из Ubuntu Ports:

```sh
apt-get update
apt-get install --no-install-recommends git ca-certificates build-essential \
  cmake ninja-build patch file binutils util-linux \
  libpcre2-dev libev-dev libc-ares-dev libmbedtls-dev libsodium-dev
```

Для файлов сборки используется `/root/cg`. Бинарники складываются в `/root/ss-tunnel`.

```sh
mkdir -p /root/cg /root/ss-tunnel
cd /root/cg
git clone --recurse-submodules \
  https://github.com/terentev/shadowsocks-libev-ubuntu-jammy0.git
cd shadowsocks-libev-ubuntu-jammy0
bash scripts/build.sh v0
sha256sum /root/ss-tunnel/ss-tunnel-v0
readelf -h /root/ss-tunnel/ss-tunnel-v0
```

Замените `v0` на номер нужной версии. Скрипт извлекает точный исходный коммит, проверяет зафиксированные ревизии трёх подмодулей, применяет патч выбранной версии и собирает только цель `ss-tunnel`. Для повторной сборки укажите новый каталог через `WORK_DIR=/root/cg/rebuild bash scripts/build.sh v0`. Сборка содержит символы для `perf`. Если патч добавляет реализацию ChaCha20 для ARM64, скрипт проверяет её на 4097 длинах датаграмм против libsodium перед сохранением бинарника. Контрольную сумму опубликованного бинарника проверяйте по `versions/SHA256SUMS`. Сборка из другого каталога может дать другую сумму из-за путей в отладочной информации.

## Установка и откат

Для установки нужен существующий init-сервис `/etc/init.d/shadowsocks-libev-tunnel`. Он запускает `/usr/bin/ss-tunnel` с рабочим конфигом и записывает PID в `/var/run/shadowsocks-libev-tunnel/shadowsocks-libev-tunnel.pid`. Собранный бинарник продолжает использовать адрес сервера, пароль и адрес назначения из конфигурации ASUS.

Внутри chroot, из каталога репозитория:

```sh
bash scripts/deploy.sh v0
/etc/init.d/shadowsocks-libev-tunnel status
```

Скрипт сохраняет исходную копию в `/root/cg/ss-tunnel-original`. Он останавливает init-сервис, удаляет старый PID-файл, атомарно заменяет `/usr/bin/ss-tunnel`, запускает сервис и проверяет PID. При ошибке установки скрипт восстанавливает предыдущий бинарник. Для возврата к первой сохранённой копии запустите `bash scripts/deploy.sh original`. На ASUS `/root/cg` и `/usr/bin` должны находиться на одной файловой системе.

Для установки готового бинарника из GitHub выполните следующие команды внутри chroot. В переменной `version` укажите нужную версию.

```sh
version=v0
(cd versions && sha256sum -c SHA256SUMS)
install -d -m 0755 /root/ss-tunnel
install -m 0755 "versions/ss-tunnel-$version" "/root/ss-tunnel/ss-tunnel-$version"
bash scripts/deploy.sh "$version"
```

## Измерения

На `evg` используется Ookla Speedtest CLI и сервер № 44898:

```sh
cd ~/cg
speedtest -s 44898 --format=json
```

Поле `bandwidth` в JSON измеряется в байтах в секунду. Для Мбит/с оно умножается на 8 и делится на 1 000 000. Для оценки стоимости туннеля CPU-время процесса делится на сумму переданных и полученных байтов из Speedtest. Один WAN-замер может зависеть от загрузки канала и сервера. При близких результатах повторяйте замер и проверяйте расход CPU вместе со скоростью.

На ASUS ядро 4.1.52. Обёртка `/usr/bin/perf` ищет инструменты для этой версии ядра. На роутере проверен доступ к событиям и профилированию через `/usr/lib/linux-tools-5.15.0-204/perf`. Чтобы запустить совместный замер, поместите `scripts/profile-router.sh` в `/root/cg` на ASUS и скопируйте `scripts/measure-evg.sh` в `~/cg` на `evg`. Вызовите `bash ~/cg/measure-evg.sh v0-r1`. Результаты остаются в `~/cg/speedtest` и `/root/cg/profiles`.


## Версии

Выбранная версия по текущим замерам — **v10**. В таблице приведены медианы доступных прогонов для каждой версии. Начальный выбор учитывает CPU на ГиБ при суммарной скорости не ниже 90% от v0. В циклах профилирования новая версия становится базой при экономии CPU от 2% и суммарной скорости не ниже 90% от предыдущей базы. При одном прогоне значения следует считать предварительными.

| Версия | База | Изменение | Замеров | Download, Мбит/с | Δ download | Upload, Мбит/с | Δ upload | CPU, с/ГиБ | Δ CPU |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| v0 | — | Исходный v3.3.6, GCC -O2 | 2 | 160.08 | +0.0% | 76.26 | +0.0% | 45.06 | +0.0% |
| v1 | v0 | Заголовок UDP-назначения подготавливается один раз | 1 | 127.29 | -20.5% | 43.99 | -42.3% | 48.38 | +7.4% |
| v2 | v0 | Отправка ответа с указателя на полезную нагрузку | 1 | 144.26 | -9.9% | 80.99 | +6.2% | 46.58 | +3.4% |
| v3 | v0 | Повторное использование двух UDP-буферов | 1 | 178.36 | +11.4% | 78.07 | +2.4% | 42.34 | -6.0% |
| v4 | v0 | LTO для цели ss-tunnel | 1 | 170.05 | +6.2% | 83.21 | +9.1% | 41.75 | -7.3% |
| v5 | v0 | Упрощённые UDP-операции ChaCha20/Salsa20 | 1 | 174.66 | +9.1% | 54.80 | -28.1% | 43.06 | -4.4% |
| v6 | v4 | Четыре блока ChaCha20-IETF за проход через ARM64 NEON | 1 | 31.20 | -80.5% | 55.74 | -26.9% | 46.07 | +2.3% |
| v7 | v4 | Одна пара хешей на проверку двух Bloom-фильтров | 1 | 107.65 | -32.8% | 58.96 | -22.7% | 47.82 | +6.1% |
| v8 | v4 | Последний элемент кэша UDP не переставляется | 1 | 177.91 | +11.1% | 82.85 | +8.6% | 43.76 | -2.9% |
| v9 | v4 | Короткие ключи UDP-кэша для сокетов IPv4 и IPv6 | 1 | 174.55 | +9.0% | 82.93 | +8.7% | 41.98 | -6.8% |
| v10 | v4 | Подготовка векторной части ChaCha20 один раз на датаграмму | 1 | 179.38 | +12.1% | 81.81 | +7.3% | 40.66 | -9.8% |

[Данные замеров](benchmarks/measurements.csv) и [сводки perf](benchmarks/profiles).

[Циклы профилирования](benchmarks/cycles.md).
