#!/bin/zsh
# 말하는 인물 영상 — 온도 관리(기본 80°C 정지 / 74°C 재개) 포함
# 예: ./scripts/talk.sh --person "photorealistic head and shoulders portrait of ..." --lines "안녕하세요.|도서관에 오신 걸 환영합니다." [--crop]
#     TEMP_HIGH=72 TEMP_LOW=66 ./scripts/talk.sh --image outputs/person.png --lines lines.txt
cd "$(dirname "$0")/.."
exec python3 scripts/cool_run.py -- .venv/bin/python scripts/talk_video.py "$@"
