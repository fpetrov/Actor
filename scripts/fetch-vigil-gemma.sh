#!/bin/sh
set -eu

cd "$(dirname "$0")/.."
directory=build/vigil-docker
weights="$directory/gemma-3-4b-it-Q4_K_M.gguf"
checksum=882e8d2db44dc554fb0ea5077cb7e4bc49e7342a1f0da57901c0802ea21a0863
source=https://huggingface.co/ggml-org/gemma-3-4b-it-GGUF/resolve/ab31416/gemma-3-4b-it-Q4_K_M.gguf

verify() {
    if command -v sha256sum >/dev/null 2>&1; then
        printf '%s  %s\n' "$checksum" "$1" | sha256sum -c -
    else
        printf '%s  %s\n' "$checksum" "$1" | shasum -a 256 -c -
    fi
}

mkdir -p "$directory"
if [ -f "$weights" ]; then
    verify "$weights"
else
    curl -fL --retry 3 -C - "$source" -o "$weights.partial"
    verify "$weights.partial"
    mv "$weights.partial" "$weights"
fi
