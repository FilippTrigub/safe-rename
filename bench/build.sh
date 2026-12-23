#!/usr/bin/env bash
# Builds every version into .cache/bench/, each as one static binary for processors with AVX2.
set -euo pipefail
cd "$(dirname "$0")/.."
out=.cache/bench
mkdir -p "$out"
RATTLE_MEMORY=${RATTLE_MEMORY:-4g} ./rattle --build-only -o "$out/rattle-default" renamer
RATTLE_MEMORY=${RATTLE_MEMORY:-4g} ./rattle --release --build-only -o "$out/rattle" renamer
c=(-std=gnu23 -O3 -march=x86-64-v3 -static -Wall -Wextra)
rust=(--edition 2024 -C opt-level=3 -C target-cpu=x86-64-v3 -C target-feature=+crt-static
      -C codegen-units=1 -C strip=symbols --check-cfg 'cfg(hashed)')
gcc "${c[@]}" bench/renamer.c -o "$out/c-gcc"
clang "${c[@]}" bench/renamer.c -o "$out/c-clang"
gcc "${c[@]}" -DHASHED bench/renamer.c -o "$out/c-hashed"
rustc "${rust[@]}" bench/renamer.rs -o "$out/rust"
rustc "${rust[@]}" --cfg hashed bench/renamer.rs -o "$out/rust-hashed"
gcc -O2 -static -Wall -Wextra bench/measure.c -o "$out/measure"
