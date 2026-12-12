#!/bin/zsh
# 원스텝 이미지 → 동영상(릴스/쇼츠 세로형) 파이프라인
# 1단계: mflux Z-Image-Turbo로 세로 고화질 이미지 생성
# 2단계: LTX-2.3 MLX(I2V)로 해당 이미지를 자연스러운 동영상으로 변환
#
# 사용법:
#   ./scripts/gen_reel.sh "이미지 프롬프트" "동영상 움직임 프롬프트"
set -e
cd "$(dirname "$0")/.."

IMG_PROMPT=${1:-}
VID_PROMPT=${2:-"Natural smooth movement, gentle breeze, cinematic realistic lighting"}

if [ -z "$IMG_PROMPT" ]; then
  echo "사용법: $0 \"이미지 프롬프트\" [\"동영상 움직임 프롬프트\"]"
  exit 1
fi

STAMP=$(date +%Y%m%d_%H%M%S)
IMG_OUT="outputs/reel_${STAMP}.png"
VID_OUT="outputs/reel_${STAMP}.mp4"

OUT="$IMG_OUT" WIDTH=${IMG_WIDTH:-768} HEIGHT=${IMG_HEIGHT:-1024} ./scripts/gen_image.sh "$IMG_PROMPT"
IMAGE="$IMG_OUT" OUT="$VID_OUT" WIDTH=${VID_WIDTH:-512} HEIGHT=${VID_HEIGHT:-768} ./scripts/gen_video.sh "$VID_PROMPT"

echo "릴스 생성 완료:"
echo "  이미지: $IMG_OUT"
echo "  동영상: $VID_OUT"
