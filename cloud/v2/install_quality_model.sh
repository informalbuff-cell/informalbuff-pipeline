#!/usr/bin/env bash
# Pinned local inference. No API keys or external model inference.
set -euo pipefail
ROOT="${1:?destination required}"
mkdir -p "$ROOT/runner" "$ROOT/model"
VARIANT="${2:-4b}"
case "$VARIANT" in
  4b) BASE="https://huggingface.co/twoody/Qwen3.5-4B-GGUF/resolve/main"; TEXT="Qwen3.5-4B-Q4_K_M.gguf"; PROJ="mmproj-F16.gguf"; TEXT_SHA="b7508d8b4a652bc020a439aafdd4ce1527d49774865ce3334a43b16dbeaa90ca"; PROJ_SHA="d293cd66fd524937c9bd5f37e802d5cdab553eae3d53979a1c02eb6d9e81b6ea";;
  2b) BASE="https://huggingface.co/SoAIHQ/Qwen3.5-2B-GGUF/resolve/main"; TEXT="Qwen3.5-2B-Q4_K_M.gguf"; PROJ="mmproj-Qwen3.5-2B-f16.gguf"; TEXT_SHA="a8b50de00b780c0f3c16f07cb041a1ecd678b6e22fd8cde91e57fe4b5031523b"; PROJ_SHA="044a0ea136cca70711ae16e23b24d754b44eab6f2462d187aee4d7c7a9503d36";;
  *) echo 'Unsupported model variant'; exit 2;;
esac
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
fetch "$BASE/$TEXT" "$ROOT/model/$TEXT"
fetch "$BASE/$PROJ" "$ROOT/model/$PROJ"
printf '%s  %s\n' "$TEXT_SHA" "$ROOT/model/$TEXT" | sha256sum -c -
printf '%s  %s\n' "$PROJ_SHA" "$ROOT/model/$PROJ" | sha256sum -c -
if [[ -n "${GITHUB_ENV:-}" ]]; then
  echo "INFORMALBUFF_LLAMA_SERVER=$SERVER" >> "$GITHUB_ENV"
  echo "LD_LIBRARY_PATH=$(dirname "$SERVER")" >> "$GITHUB_ENV"
  echo "INFORMALBUFF_QWEN_DIR=$ROOT/model" >> "$GITHUB_ENV"
  echo "INFORMALBUFF_QWEN_VARIANT=$VARIANT" >> "$GITHUB_ENV"
fi
