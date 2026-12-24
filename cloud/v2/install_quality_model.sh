#!/usr/bin/env bash
# Pinned local inference. No API keys or external model inference.
set -euo pipefail
ROOT="${1:?destination required}"
mkdir -p "$ROOT/runner" "$ROOT/model"
BASE="https://huggingface.co/twoody/Qwen3.5-4B-GGUF/resolve/main"
fetch() {
  local url="$1" out="$2"
  if [[ ! -s "$out" ]]; then
    curl --fail --location --retry 2 "$url" -o "$out.part"
    mv "$out.part" "$out"
  fi
}
fetch "https://github.com/ggml-org/llama.cpp/releases/download/b11146/llama-b11146-bin-ubuntu-x64.tar.gz" "$ROOT/llama.tar.gz"
tar -xzf "$ROOT/llama.tar.gz" -C "$ROOT/runner"
SERVER="$(find "$ROOT/runner" -type f -name llama-server | head -1)"
test -n "$SERVER"
fetch "$BASE/Qwen3.5-4B-Q4_K_M.gguf" "$ROOT/model/Qwen3.5-4B-Q4_K_M.gguf"
fetch "$BASE/mmproj-F16.gguf" "$ROOT/model/mmproj-F16.gguf"
printf '%s  %s\n' 'b7508d8b4a652bc020a439aafdd4ce1527d49774865ce3334a43b16dbeaa90ca' "$ROOT/model/Qwen3.5-4B-Q4_K_M.gguf" | sha256sum -c -
printf '%s  %s\n' 'd293cd66fd524937c9bd5f37e802d5cdab553eae3d53979a1c02eb6d9e81b6ea' "$ROOT/model/mmproj-F16.gguf" | sha256sum -c -
if [[ -n "${GITHUB_ENV:-}" ]]; then
  echo "INFORMALBUFF_LLAMA_SERVER=$SERVER" >> "$GITHUB_ENV"
  echo "LD_LIBRARY_PATH=$(dirname "$SERVER")" >> "$GITHUB_ENV"
  echo "INFORMALBUFF_QWEN_DIR=$ROOT/model" >> "$GITHUB_ENV"
fi
