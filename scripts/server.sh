#!/bin/zsh
# Qwen4-35B-A3B 로컬 서버 실행
#   웹 채팅:   http://localhost:8080
#   OpenAI API: http://localhost:8080/v1  (model 이름: qwen4)
#
# 환경변수로 조절:
#   QUANT=UD-IQ4_XS   사용할 양자화 폴더
#   CTX=32768         컨텍스트 길이 (최대 1048576, 메모리 허용 범위에서 늘리기)
#   THINK=on|off      생각(추론) 모드
#   EFFORT=high       추론 강도: xhigh | high | low
#   PORT=8080
#   VISION=1          이미지 입력 사용 (메모리 ~1GB 추가, qwen4 전용)
#   LLM=qwen4         모델 선택: qwen4(기본, 검열해제) | qwen36 | qwen36-ab | gemma4 | gemma4-ab
#                     예) LLM=qwen36 THINK=off CTX=65536 ./scripts/server.sh   (코딩용)
#                     없는 모델은 ./scripts/get_llm.sh <키> 로 받기
cd "$(dirname "$0")/.."
LLM=${LLM:-qwen4}
if [ "$LLM" != qwen4 ]; then
  source scripts/llm_models.sh
  llm_info "$LLM" || { echo "알 수 없는 LLM: $LLM (qwen4, qwen36, qwen36-ab, gemma4, gemma4-ab)"; exit 1; }
  [ -f "$LLM_PATH" ] || { echo "모델 없음: $LLM_PATH — ./scripts/get_llm.sh $LLM 먼저 실행"; exit 1; }
  CTX=${CTX:-65536}
  THINK=${THINK:-on}
  PORT=${PORT:-8080}
  ARGS=(
    -m "$LLM_PATH" --alias "$LLM"
    --host 127.0.0.1 --port $PORT
    -c $CTX -ngl ${NGL:-auto} -b 512 -ub 256 -ctk q8_0 -ctv q8_0 -fa on --jinja
    # 벤치(2026-12-12): 슬롯 2 + mmap 끔이 가장 빠름 (qwen36 36.1→39.3 tok/s, 프롬프트 616→685 tok/s)
    -np ${NP:-2} --kv-unified --load-mode none
  )
  case "$LLM" in
    gemma4*) ARGS+=(--temp 1.0 --top-p 0.95 --top-k 64 --min-p 0.0) ;;
    *)       ARGS+=(--temp 0.6 --top-p 0.95 --top-k 20 --min-p 0.0) ;;
  esac
  [ "$THINK" = off ] && ARGS+=(--reasoning off)
  echo "LLM=$LLM  ($LLM_PATH)  CTX=$CTX  THINK=$THINK  → http://127.0.0.1:$PORT/v1"
  exec llama.cpp/build/bin/llama-server "${ARGS[@]}" "$@"
fi
QUANT=${QUANT:-UD-IQ4_XS}
CTX=${CTX:-32768}
NGL=${NGL:-24}
THINK=${THINK:-on}
EFFORT=${EFFORT:-high}
PORT=${PORT:-8080}
DIR=models/Qwen4-35B-A3B-GGUF
MODEL=$(ls $DIR/$QUANT/*-00001-of-*.gguf 2>/dev/null | head -1)
[ -n "$MODEL" ] || { echo "모델 없음: $DIR/$QUANT — ./scripts/setup.sh 먼저 실행"; exit 1; }

ARGS=(
  -m "$MODEL" --alias qwen4
  --host 127.0.0.1 --port $PORT
  -c $CTX -ngl $NGL -b 512 -ub 256 -ctk q8_0 -ctv q8_0 -fa on --jinja
  # 20B n-gram 임베딩(engram)은 SSD에서 필요할 때만 읽음 → RAM 절약
  --load-mode mmap --lazy-mode on -ot per_layer_token_embd=CPU
  # 내장 MTP로 추측 디코딩 (더 빠름)
  --spec-type draft-mtp --spec-draft-n-max 2
  --top-k 20 --min-p 0.0
)
if [ "$THINK" = off ]; then
  ARGS+=(--reasoning off --temp 0.7 --top-p 0.8 --presence-penalty 1.5)
else
  ARGS+=(--reasoning-effort $EFFORT --temp 1.0 --top-p 0.95)
fi
if [ "$VISION" = 1 ]; then
  if [ -f "$DIR/mmproj-BF16.gguf" ]; then
    ARGS+=(--mmproj "$DIR/mmproj-BF16.gguf")
  else
    ARGS+=(--mmproj "$DIR/mmproj-F16.gguf")
  fi
fi

exec llama.cpp/build/bin/llama-server "${ARGS[@]}" "$@"
