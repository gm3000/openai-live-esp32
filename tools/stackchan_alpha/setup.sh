#!/bin/bash
# Clean installation for Apple Silicon. Does not change the active 5.5 environment.
set -eo pipefail
umask 077
here=$(cd "$(dirname "$0")" && pwd)
A="${STACKCHAN_ALPHA_HOME:-$HOME/.local/share/stackchan-alpha}"
python="${PYTHON312:-$HOME/miniconda3/bin/python3.12}"
"$python" -c 'import sys; assert sys.version_info[:2] == (3, 12)'
mkdir -p "$A"
cd "$A"
if [[ -e official || -e idf || -e tools ]]; then
    echo "Choose an empty STACKCHAN_ALPHA_HOME for setup. Use build.sh for an installed environment." >&2
    exit 1
fi
git clone --depth 1 -o upstream https://github.com/m5stack/StackChan.git official
rev=1f49cfe8a7e77130f996eaeeeef251fe644f9d7e
if [[ $(git -C official rev-parse HEAD) != "$rev" ]]; then
    git -C official fetch --depth 1 upstream "$rev"
fi
git -C official switch -c alpha/stackchan-v1 "$rev"
git -C official remote add origin git@github.com:gm3000/StackChan.git
"$python" official/firmware/fetch_repos.py
git clone --depth 1 --branch v6.1 https://github.com/espressif/esp-idf.git idf
test "$(git -C idf rev-parse HEAD)" = fff9895c82d744c7237be8847347bdd1b07c6643
git -C idf submodule update --init --recursive --depth 1 --jobs 6
"$python" -m venv boot
boot/bin/python -m pip install cmake==3.31.10 ninja==1.13.2
export IDF_TOOLS_PATH="$A/tools" PATH="$(dirname "$python"):$A/boot/bin:$PATH"
(cd idf && ./install.sh esp32s3)
bash "$here/build.sh" prepare
