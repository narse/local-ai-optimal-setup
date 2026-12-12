#!/bin/zsh
# llama.cpp 최신으로 업데이트 (Qwen4 지원 개선/버그 수정 반영)
set -e
cd "$(dirname "$0")/../llama.cpp"
git pull --ff-only
cmake --build build --config Release -j --target llama-cli llama-server llama-mtmd-cli
