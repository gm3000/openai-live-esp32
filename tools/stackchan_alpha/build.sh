#!/bin/bash
# Offline hardware boundary: no flashing or sessions. Voice uses private pairing credentials.
set -eo pipefail
umask 077
here=$(cd "$(dirname "$0")" && pwd)
export LIVE_SDK_ROOT=$(cd "$here/../.." && pwd)
A="${STACKCHAN_ALPHA_HOME:-$HOME/.local/share/stackchan-alpha}"
export IDF_TOOLS_PATH="$A/tools" IDF_COMPONENT_CACHE_PATH="$A/cache"
export LIVE_PEER_DEPS_DIR="$A/peer"
export PATH="$A/tools/python_env/idf6.1_py3.12_env/bin:$A/boot/bin:$PATH"
export IDF_COMPONENT_CHECK_NEW_VERSION=0
unset LIVE_VOICE_PRIVATE_DIR IDF_TARGET SDKCONFIG_DEFAULTS
cd "$A"
source "$A/idf/export.sh" >/dev/null
set -u
fw="$A/official/firmware"
test "$(git -C "$fw" rev-parse HEAD)" = 1f49cfe8a7e77130f996eaeeeef251fe644f9d7e
test "$(git -C "$IDF_PATH" rev-parse HEAD)" = fff9895c82d744c7237be8847347bdd1b07c6643
case ${1:-} in
  official)
    cd "$fw"
    cmake -S tests -B "$A/host-tests" -G Ninja
    cmake --build "$A/host-tests"
    ctest --test-dir "$A/host-tests" --output-on-failure
    idf.py build
    exit ;;
  prepare)
    cd "$LIVE_SDK_ROOT"
    PYTHONPATH=tools python -c 'import prepare_peer, os, pathlib; prepare_peer.prepare(pathlib.Path(os.environ["LIVE_PEER_DEPS_DIR"]), native_crypto=True)'
    exit ;;
  verify)
    for mode in probe combined; do
        (cd "$A/$mode" && xtensa-esp-elf-nm build/*.elf >build/alpha.symbols)
    done
    python "$here/report.py"
    exit ;;
  probe|combined|voice) ;;
  *) echo "Usage: bash $0 official|prepare|probe|combined|voice|verify"; exit 2 ;;
esac

mkdir -p "$A/$1"
cd "$A/$1"
if [[ $1 == probe ]]; then
    cp "$here"/{CMakeLists.txt,dependencies.lock,sdkconfig.defaults} "$fw/partitions.csv" .
    cp -R "$here/main" .
    name=stackchan_link_probe
else
    # A separate link test with Xiaozhi still present.
    for folder in main components xiaozhi-esp32; do
        mkdir -p "$folder"
        rsync -a --exclude .git/ "$fw/$folder/" "$folder/"
    done
    cp "$fw"/{CMakeLists.txt,dependencies.lock,partitions.csv,sdkconfig.defaults} .
    python - <<'PY'
from pathlib import Path
p=Path("CMakeLists.txt")
s=p.read_text()
anchor="include($ENV{IDF_PATH}/tools/cmake/project.cmake)"
assert s.count(anchor)==1
p.write_text(s.replace(anchor, """set(EXTRA_COMPONENT_DIRS
  "$ENV{LIVE_PEER_DEPS_DIR}/mbedtls"
  "$ENV{LIVE_SDK_ROOT}/components/live"
  "$ENV{LIVE_SDK_ROOT}/components/live_peer")
""" + anchor))
p=Path("main/CMakeLists.txt")
with p.open("a") as f:
    f.write("""
target_link_libraries(${COMPONENT_LIB} PUBLIC idf::live_esp32)
target_link_options(${COMPONENT_LIB} INTERFACE
    -Wl,-u,live_esp32_init -Wl,-u,live_esp32_start -Wl,-u,live_esp32_stop -Wl,-u,live_esp32_status)
""")
PY
    grep -E '^CONFIG_(MBEDTLS|FREERTOS)' "$here/sdkconfig.defaults" >sdkconfig.defaults.local
    echo 'CONFIG_MBEDTLS_DYNAMIC_BUFFER=n' >>sdkconfig.defaults.local
    if [[ $1 == voice ]]; then
        export ALPHA_PRIVATE_DIR="$HOME/.local/share/stackchan-v01/terminal/private"
        test -s "$ALPHA_PRIVATE_DIR/live_voice_secrets.h"
        cp "$LIVE_SDK_ROOT/examples/stackchan_hybrid/partitions.csv" .
        python "$here/voice.py"
    fi
    name=stack-chan
fi

# Only the old 2.4.1 manifest is omitted. Both projects pin the official codec.
mkdir -p components/live_esp32
rsync -a --exclude idf_component.yml "$LIVE_SDK_ROOT/components/live_esp32/" components/live_esp32/
idf.py build
xtensa-esp-elf-nm "build/$name.elf" >build/alpha.symbols
for sym in live_esp32_init live_esp32_start live_esp32_stop live_esp32_status peer_connection_create dtls_srtp_init mbedtls_ssl_handshake srtp_protect usrsctp_init_nothreads esp_opus_dec_decode esp_opus_enc_process; do
    grep -E " T $sym$" build/alpha.symbols
done
for option in SSL_PROTO_DTLS SSL_DTLS_SRTP SSL_KEEP_PEER_CERTIFICATE CERTIFICATE_BUNDLE; do
    grep -x "CONFIG_MBEDTLS_${option}=y" sdkconfig
done
if [[ $1 == voice ]]; then bash "$here/verify_voice.sh"; fi
