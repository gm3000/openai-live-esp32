#!/bin/bash
set -eu
cd "$(dirname "$0")"
export PATH="$HOME/.local/share/stackchan-v01/host/bin:/opt/homebrew/bin:$PATH"
deps="${LIVE_PEER_DEPS_DIR:-$HOME/.local/share/stackchan-v01/vendor/peer}"
flags=()
if [[ -d "$deps/mbedtls-source" && ! -e build/CMakeCache.txt ]]; then
  mkdir -p build/vendor
  for dir in mbedtls-source srtp usrsctp; do
    cp -R "$deps/$dir" build/vendor/
  done
fi
if [[ -d build/vendor/mbedtls-source ]]; then
  flags+=("-DFETCHCONTENT_SOURCE_DIR_MBEDTLS=$PWD/build/vendor/mbedtls-source"
          "-DFETCHCONTENT_SOURCE_DIR_SRTP=$PWD/build/vendor/srtp"
          "-DFETCHCONTENT_SOURCE_DIR_USRSCTP=$PWD/build/vendor/usrsctp")
fi
cmake -S . -B build -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_PREFIX_PATH=/opt/homebrew "${flags[@]}"
cmake --build build --target stackchan stackchan_lan stackchan_vision -j 6
