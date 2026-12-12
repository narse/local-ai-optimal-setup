#!/bin/zsh
# 로컬 이미지(mflux Z-Image-Turbo) + 동영상(LTX-2.3 MLX) 모델 다운로드
# 24GB 맥 최적화: 총 약 32GB (이미지 ~5.5GB + 비디오 distilled ~19.1GB + 텍스트 인코더 ~7GB)
set -e
cd "$(dirname "$0")/.."

MODE=${1:-all}   # all | image | video

download_image() {
  echo "[1/2] 이미지 모델 다운로드 중: mflux-community/z-image-turbo-mflux-q4 (~5.5GB)..."
  image/.venv/bin/python -c '
from huggingface_hub import snapshot_download
snapshot_download("mflux-community/z-image-turbo-mflux-q4")
'
  echo "이미지 모델 다운로드 완료."
}

download_video() {
  echo "[2/2] 동영상 모델(distilled 경량 세트) 다운로드 중: models/ltx-2.3-mlx-q4 (~19.1GB)..."
  mkdir -p models/ltx-2.3-mlx-q4
  video/ltx-2-mlx/.venv/bin/python -c '
from huggingface_hub import snapshot_download
snapshot_download(
    "dgrauet/ltx-2.3-mlx-q4",
    local_dir="models/ltx-2.3-mlx-q4",
    allow_patterns=[
        "*.json",
        "LICENSE",
        "README.md",
        "transformer-distilled-1.1.safetensors",
        "connector.safetensors",
        "spatial_upscaler_x2_v1_1.safetensors",
        "vae_decoder.safetensors",
        "vae_encoder.safetensors",
        "audio_vae.safetensors",
        "vocoder.safetensors",
    ],
)
print("Gemma-3 텍스트 인코더 다운로드 중 (~7GB)...")
snapshot_download("mlx-community/gemma-3-12b-it-4bit")
'
  echo "동영상 모델 다운로드 완료."
}

case "$MODE" in
  image) download_image ;;
  video) download_video ;;
  all)   download_image; download_video ;;
  *)     echo "사용법: $0 [all|image|video]"; exit 1 ;;
esac

echo "준비 완료! ./scripts/gen_image.sh 또는 ./scripts/gen_video.sh 를 실행하세요."
