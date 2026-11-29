#!/usr/bin/env bash
set -euo pipefail

version=${1:?Укажите версию, например v0}
[[ $version =~ ^v[0-9]+$ ]]
repository=$(cd -- "$(dirname -- "$0")/.." && pwd)
work=${WORK_DIR:-/root/cg}
out=${OUTPUT_DIR:-/root/ss-tunnel}
jobs=${BUILD_JOBS:-3}

. /etc/os-release
[[ $VERSION_CODENAME == jammy && $(dpkg --print-architecture) == arm64 ]]

mkdir -p "$work/builds/$version" "$work/tmp" "$out"
build=$(realpath "$work/builds/$version")
export TMPDIR=$(realpath "$work/tmp")
source_dir=$build/source
mkdir "$source_dir"
upstream=c5e8788013a37afe54ea1c2b7c03395cccc663cf
git -C "$repository" archive "$upstream" | tar -xf - -C "$source_dir"

for module in libbloom libcork libipset; do
    expected=$(git -C "$repository" ls-tree "$upstream" "$module" | awk '{print $3}')
    [[ $(git -C "$repository/$module" rev-parse HEAD) == "$expected" ]]
    git -C "$repository/$module" archive "$expected" | tar -xf - -C "$source_dir/$module"
done
if [[ $version != v0 ]]; then
    patch_file=$repository/patches/ss-tunnel-$version.patch
    [[ -s $patch_file ]]
    patch -s -d "$source_dir" -p1 <"$patch_file"
fi

cmake_options=(-DBUILD_TESTING=OFF)
if [[ $version == v23 ]]; then
    cmake_options+=(-DWITH_TUNNEL_OPENSSL_AES_GCM=ON)
fi
cmake -S "$source_dir" -B "$build/ninja" -G Ninja "${cmake_options[@]}"
cmake --build "$build/ninja" --target ss-tunnel --parallel "$jobs"
if [[ -f $source_dir/tests/test-chacha20-arm64.c ]]; then
    cc -O2 -Wall -Wextra -Werror -I "$source_dir/src" \
        "$source_dir/tests/test-chacha20-arm64.c" -lsodium -o "$build/test-chacha20-arm64"
    "$build/test-chacha20-arm64"
fi
if [[ -f $source_dir/tests/test-ppbloom-compat.c ]]; then
    git -C "$repository" show "$upstream:src/ppbloom.c" >"$build/ppbloom-original.c"
    bash "$repository/scripts/test-ppbloom.sh" "$source_dir" "$build/ppbloom-original.c" "$build"
fi
install -m 0755 "$build/ninja/bin/ss-tunnel" "$out/ss-tunnel-$version"
readelf -h "$out/ss-tunnel-$version" | grep 'AArch64'
sha256sum "$out/ss-tunnel-$version"
