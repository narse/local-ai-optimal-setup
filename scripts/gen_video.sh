#!/bin/zsh
# 로컬 동영상 생성 (Apple Silicon MLX - LTX-2.3 Distilled + Low-RAM)
# 텍스트→동영상(T2V) 및 이미지→동영상(I2V) 모두 지원
# 사용법:
#   ./scripts/gen_video.sh "동작 프롬프트"
#   IMAGE=outputs/img_xxx.png ./scripts/gen_video.sh "She smiles and turns slowly toward the camera, gentle ocean breeze"
#   WIDTH=512 HEIGHT=768 FRAMES=97 FPS=24 ./scripts/gen_video.sh "프롬프트"
set -e
cd "$(dirname "$0")/.."
./scripts/free_llm.sh

PROMPT=${1:-}
if [ -z "$PROMPT" ]; then
  echo "사용법: $0 \"영문 동작 프롬프트\""
  echo "I2V 예시: IMAGE=outputs/photo.png $0 \"Natural slow motion, gentle breeze moving hair, soft sunlight\""
  exit 1
fi
shift

if [ ! -d "models/ltx-2.3-mlx-q4" ]; then
  echo "동영상 모델이 없습니다. 먼저 ./scripts/setup_media.sh video 를 실행합니다..."
  ./scripts/setup_media.sh video
fi

mkdir -p outputs
STAMP=$(date +%Y%m%d_%H%M%S)
OUT=${OUT:-outputs/vid_${STAMP}.mp4}
WIDTH=${WIDTH:-512}
HEIGHT=${HEIGHT:-768}
FRAMES=${FRAMES:-97}
FPS=${FPS:-24}
MODEL=${MODEL:-models/ltx-2.3-mlx-q4}

ARGS=(
  generate
  --model "$MODEL"
  --distilled
  --low-ram
  --prompt "$PROMPT"
  -W "$WIDTH"
  -H "$HEIGHT"
  -f "$FRAMES"
  --frame-rate "$FPS"
  -o "$OUT"
)

[ -n "$IMAGE" ] && ARGS+=(--image "$IMAGE")
[ -n "$SEED" ] && ARGS+=(--seed "$SEED")
if [ -n "$LORA" ]; then
  ARGS+=(--lora "$LORA" "${LORA_SCALE:-1.0}")
fi

video/ltx-2-mlx/.venv/bin/ltx-2-mlx "${ARGS[@]}" "$@"
echo "저장 완료: $OUT"
