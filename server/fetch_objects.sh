#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p build
model=build/YOLOv3FP16.mlmodel
digest=276afae53da362e25ad21c827f8a929a8512254b1343433d970e725a0de57d8f
if [[ ! -f "$model" ]]; then
  tmp=$(mktemp build/objects.XXXXXX)
  trap 'rm -f "$tmp"' EXIT
  curl -fsSL --retry 2 'https://ml-assets.apple.com/coreml/models/Image/ObjectDetection/YOLOv3/YOLOv3FP16.mlmodel' -o "$tmp"
  echo "$digest  $tmp" | shasum -a 256 -c -
  mv "$tmp" "$model"
fi
echo "$digest  $model" | shasum -a 256 -c -
