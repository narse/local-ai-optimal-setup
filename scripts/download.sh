#!/bin/zsh
# aria2로 모델 다운로드 (연결 8개 병렬, 끊겨도 다시 실행하면 이어받기)
# 모델: SC117/Qwen4-35B-A3B-abliterated-UD-GGUF (검열 해제 / abliterated 버전)
cd "$(dirname "$0")/.."
QUANT=${QUANT:-UD-IQ4_XS}
BASE=https://huggingface.co/SC117/Qwen4-35B-A3B-abliterated-UD-GGUF/resolve/main
DIR=models/Qwen4-35B-A3B-GGUF
LIST=$(mktemp)
FILES=(
  "$QUANT/Qwen4-35B-A3B-abliterated-$QUANT-00001-of-00002.gguf"
  "$QUANT/Qwen4-35B-A3B-abliterated-$QUANT-00002-of-00002.gguf"
)
[ -f "$DIR/mmproj-F16.gguf" ] || FILES+=("mmproj-BF16.gguf")
for f in "${FILES[@]}"; do
  printf "%s\n  dir=%s\n  out=%s\n" "$BASE/$f" "$DIR/$(dirname $f)" "$(basename $f)" >> $LIST
done
aria2c -i $LIST -c -x 8 -s 8 -j 3 --file-allocation=none --summary-interval=30 \
  --retry-wait=5 --max-tries=0 --console-log-level=warn
rm -f $LIST
