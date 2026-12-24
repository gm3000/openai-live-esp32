#!/bin/bash
# Run once on the Mac mini, as the user who owns the mobile service.
set -euo pipefail
umask 077
export LC_ALL=en_US.UTF-8
cd "$HOME/.local/share/stackchan-mobile"
mkdir -p math17
cd math17
name=sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2024-07-17
if [[ ! -x .venv/bin/python ]]; then
  /opt/homebrew/bin/python3.13 -m venv .venv
fi
.venv/bin/python -m pip install --only-binary=:all: --disable-pip-version-check --timeout 100 \
  numpy==2.5.5 kaldi-native-fbank==1.24.0 onnxruntime==1.32.0
if [[ ! -f $name/model.int8.onnx || ! -f $name/tokens.txt ]]; then
  curl --fail --location --silent --show-error --retry 2 --proto '=https' \
    "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/$name.tar.bz2" -o "$name.tar.bz2"
  tar -xjf "$name.tar.bz2" "$name/model.int8.onnx" "$name/tokens.txt"
fi
cd "$name"
shasum -a 256 -c - <<'CHECKSUMS'
c71f0ce00bec95b07744e116345e33d8cbbe08cef896382cf907bf4b51a2cd51  model.int8.onnx
f449eb28dc567533d7fa59be34e2abca8784f771850c78a47fb731a31429a1dc  tokens.txt
CHECKSUMS
