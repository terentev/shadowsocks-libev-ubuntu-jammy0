#!/usr/bin/env bash
set -euo pipefail

source_dir=${1:?Patched source directory is required}
upstream_ppbloom=${2:?Upstream ppbloom.c is required}
out=${3:?Test output directory is required}
bloom=$source_dir/libbloom
includes=(-I "$source_dir/src" -I "$bloom" -I "$bloom/murmur2")
cc -O2 "${includes[@]}" \
    -Dppbloom_init=upstream_ppbloom_init -Dppbloom_check=upstream_ppbloom_check \
    -Dppbloom_add=upstream_ppbloom_add -Dppbloom_free=upstream_ppbloom_free \
    -c "$upstream_ppbloom" -o "$out/ppbloom-upstream.o"
cc -O2 -DMODULE_TUNNEL "${includes[@]}" \
    "$source_dir/tests/test-ppbloom-compat.c" "$source_dir/src/ppbloom.c" \
    "$bloom/bloom.c" "$bloom/murmur2/MurmurHash2.c" "$out/ppbloom-upstream.o" -lm \
    -o "$out/test-ppbloom-compat"
"$out/test-ppbloom-compat"
