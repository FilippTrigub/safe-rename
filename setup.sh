#!/usr/bin/env bash
# Installs Rattle in a local Docker image and checks that it works.
#
# Uses the unofficial prebuilt toolchain from github.com/mikamika06/rattleup,
# with pinned checksums. The compiler's checksum matches independent builds
# reported in github.com/anthropics/rattle/issues/13. The prebuilt library
# proofs in the archive have no such confirmation and are taken on trust.
#
# Usage: ./setup.sh      Remove again with: docker rmi rattle-local:3237c1496
set -euo pipefail

readonly IMAGE=rattle-local:3237c1496
readonly ASSET=rattle-x86_64-linux
readonly URL=https://github.com/mikamika06/rattleup/releases/download/rattle-3237c1496/$ASSET.tar.zst
readonly ARCHIVE_SHA=71fce15c5c67b74e81a5236d9e5d1a3018adb6ad7244cd82bafa6cd810b3d78f
readonly COMPILER_SHA=f33002fbf311d44a0c1d4df229dbcbed5bdb06e401a992fb12f615fdc35747e0
readonly DOWNLOADS=${XDG_CACHE_HOME:-$HOME/.cache}/rattle-setup

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)

say() { printf '\n==> %s\n' "$*"; }
die() { printf 'setup: %s\n' "$*" >&2; exit 1; }

check_machine() {
  [ "$(uname -sm)" = "Linux x86_64" ] || die "Rattle needs x86-64 Linux"
  grep -qw avx2 /proc/cpuinfo || die "Rattle needs a processor with AVX2"
  command -v curl >/dev/null || die "curl is missing"
  docker info >/dev/null 2>&1 || die "Docker is not running, or you may not use it"
}

download() {
  local file=$DOWNLOADS/$ASSET.tar.zst
  mkdir -p "$DOWNLOADS"
  if ! echo "$ARCHIVE_SHA  $file" | sha256sum --check --status 2>/dev/null; then
    say "Downloading the toolchain (about 0.9 GB)"
    curl -fL --retry 3 --progress-bar -o "$file" "$URL"
    echo "$ARCHIVE_SHA  $file" | sha256sum --check --status ||
      die "checksum mismatch for $file; not installing it"
  fi
}

build_image() {
  say "Building the image $IMAGE"
  docker build --tag "$IMAGE" --file - \
    --build-arg "ASSET=$ASSET" --build-arg "COMPILER_SHA=$COMPILER_SHA" \
    "$DOWNLOADS" <<'DOCKERFILE'
# debian:stable-slim on 2026-12-22
ARG BASE=debian@sha256:09afc6087a444deec19abd798c3329eb75ced50e45e37455e4fe638ef4bc84db
FROM ${BASE} AS unpack
ARG ASSET
ARG COMPILER_SHA
RUN apt-get update && apt-get install -y --no-install-recommends zstd
COPY ${ASSET}.tar.zst /tmp/toolchain.tar.zst
RUN mkdir /opt/rattle \
 && zstd -dc /tmp/toolchain.tar.zst | tar -xf - -C /opt/rattle --strip-components=1 --no-same-owner \
 && cd /opt/rattle && sha256sum --quiet -c SHA256SUMS \
 && echo "${COMPILER_SHA}  bin/rattle" | sha256sum -c - \
 && chmod -R a+rX /opt/rattle

FROM ${BASE}
COPY --from=unpack /opt/rattle /opt/rattle
ENV RATTLE_HOME=/opt/rattle PATH=/opt/rattle/bin:/usr/local/bin:/usr/bin:/bin
WORKDIR /work
DOCKERFILE
}

smoke_test() {
  local output status=0
  say "Checking: hello world compiles, proves and runs"
  output=$("$here/rattle" --proved /opt/rattle/examples/hello.rt)
  [ "$output" = hello ] || die "expected 'hello', got '$output'"

  say "Checking: a program with a contract proves"
  "$here/rattle" --proved /opt/rattle/examples/width || status=$?
  [ "$status" = 6 ] || die "the example should exit with 6, got $status"
}

check_machine
if docker image inspect "$IMAGE" >/dev/null 2>&1; then
  say "$IMAGE is already installed"
else
  download
  build_image
  rm -f "$DOWNLOADS/$ASSET.tar.zst"
fi
smoke_test

say "Rattle works. Next, from $here:"
echo "  ./rattle FILE.rt             quick run, nothing proved"
echo "  ./rattle --proved CRATE_DIR  check the proofs, then run"
