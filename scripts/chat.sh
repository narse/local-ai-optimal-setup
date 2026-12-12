#!/bin/zsh
# 터미널에서 바로 대화 (서버 없이)
cd "$(dirname "$0")/.."
QUANT=${QUANT:-UD-IQ4_XS}
MODEL=$(ls models/Qwen4-35B-A3B-GGUF/$QUANT/*-00001-of-*.gguf | head -1)
exec llama.cpp/build/bin/llama-cli -m "$MODEL" -c ${CTX:-32768} -ngl ${NGL:-24} -b 512 -ub 256 -ctk q8_0 -ctv q8_0 -fa on --jinja \
  --load-mode mmap --lazy-mode on -ot per_layer_token_embd=CPU \
  --temp 1.0 --top-p 0.95 --top-k 20 --min-p 0.0 "$@"
