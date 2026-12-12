#!/bin/zsh
# 처음 한 번만: llama.cpp 빌드 + Python 환경 + 모델 다운로드 (~33GB)
set -e
cd "$(dirname "$0")/.."
ROOT=$PWD
QUANT=${QUANT:-UD-IQ4_XS}   # 24GB 맥 권장. 메모리 부족하면 QUANT=UD-Q3_K_XL 또는 UD-IQ2_XS ./scripts/setup.sh

if [ ! -x llama.cpp/build/bin/llama-server ]; then
  [ -d llama.cpp ] || git clone --depth 1 https://github.com/ggml-org/llama.cpp
  cmake llama.cpp -B llama.cpp/build -DBUILD_SHARED_LIBS=OFF
  cmake --build llama.cpp/build --config Release -j --target llama-cli llama-server llama-mtmd-cli
fi

[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q -U huggingface_hub openai

command -v aria2c >/dev/null || brew install aria2
QUANT=$QUANT ./scripts/download.sh
echo "완료. ./scripts/server.sh 로 실행하세요."
