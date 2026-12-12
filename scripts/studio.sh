#!/bin/zsh
# 로컬 스토리 → 실사 이미지 · 동영상 웹 스튜디오 실행 (http://127.0.0.1:8090)
cd "$(dirname "$0")/.."
PORT=${PORT:-8090}
exec .venv/bin/python scripts/story_reel.py --serve --port "$PORT"
