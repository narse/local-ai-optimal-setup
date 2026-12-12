#!/bin/zsh
# 로컬 이미지 생성 (Apple Silicon MLX - mflux Z-Image-Turbo)
# 사용법:
#   ./scripts/gen_image.sh "프롬프트"
#   WIDTH=768 HEIGHT=1024 STEPS=9 ./scripts/gen_image.sh "프롬프트"
#   LORA=/path/to/lora.safetensors LORA_SCALE=0.8 ./scripts/gen_image.sh "프롬프트"
#   LORA="models/loras/z_image_realism.safetensors:0.8,models/loras/physioshade_zit.safetensors:0.7" ./scripts/gen_image.sh "프롬프트"
#   OUT=outputs/my.png ./scripts/gen_image.sh "프롬프트"
set -e
cd "$(dirname "$0")/.."
./scripts/free_llm.sh

PROMPT=${1:-}
if [ -z "$PROMPT" ]; then
  echo "사용법: $0 \"영문 프롬프트\""
  echo "예시:  $0 \"photorealistic portrait of a young adult woman in a stylish bikini on a sunny tropical beach, natural lighting, 35mm film, high detail\""
  exit 1
fi
shift

mkdir -p outputs
STAMP=$(date +%Y%m%d_%H%M%S)
OUT=${OUT:-outputs/img_${STAMP}.png}
WIDTH=${WIDTH:-640}
HEIGHT=${HEIGHT:-864}
STEPS=${STEPS:-7}
MODEL=${MODEL:-mflux-community/z-image-turbo-mflux-q4}
LOW_RAM=${LOW_RAM:-0}

ARGS=(
  --model "$MODEL"
  --base-model z-image-turbo
  --prompt "$PROMPT"
  --width "$WIDTH"
  --height "$HEIGHT"
  --steps "$STEPS"
  --output "$OUT"
)

[ "$LOW_RAM" = 1 ] && ARGS+=(--low-ram)
[ -n "$SEED" ] && ARGS+=(--seed "$SEED")
[ -n "$IMAGE" ] && ARGS+=(--image-path "$IMAGE" --image-strength "${STRENGTH:-0.65}")
# LORA: 하나면 "path" (LORA_SCALE 사용), 여러 개면 "a.safetensors:0.8,b.safetensors:0.6"
if [ -n "$LORA" ]; then
  for item in ${(s:,:)LORA}; do
    if [[ "$item" == *:* ]]; then
      ARGS+=(--lora "${item%:*}" "${item##*:}")
    else
      ARGS+=(--lora "$item" "${LORA_SCALE:-0.8}")
    fi
  done
fi

image/.venv/bin/mflux-generate-z-image-turbo "${ARGS[@]}" "$@"
echo "저장 완료: $OUT"
