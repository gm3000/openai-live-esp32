#!/bin/bash
set -eu
cd "$(dirname "$0")/../.."
A=${STACKCHAN_ALPHA_HOME:-$HOME/.local/share/stackchan-alpha}
tmp=$(mktemp -d)
clang++ -std=c++17 -fsanitize=address,undefined -DSTACKCHAN_PSA_LAN \
  -Iprotocol -I"$A/peer/mbedtls-source/tf-psa-crypto/drivers/builtin/include" -I"$A/peer/mbedtls-source/tf-psa-crypto/include" -I"$A/peer/mbedtls-source/include" \
  protocol/lan.cpp tools/stackchan_alpha/test_pair.cpp \
  "$A/peer-tests/_deps/mbedtls-build/library/libtfpsacrypto.a" -o "$tmp/check"
"$tmp/check" "$PWD/server/build/libstackchan_lan.dylib"
