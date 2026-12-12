#!/bin/zsh
# 로컬 LLM 서버 전환 (백그라운드 실행, 포트 8080 하나만 사용)
#   ./scripts/llm.sh qwen36        코딩 추천1 (생각 끔, 64K 컨텍스트)
#   ./scripts/llm.sh gemma4        코딩 추천2 (경량)
#   ./scripts/llm.sh qwen36-ab     검열해제판 (없으면 ./scripts/get_llm.sh qwen36-ab)
#   ./scripts/llm.sh qwen4         기본 모델(영상 파이프라인용)
#   ./scripts/llm.sh auto          자동 전환 모드: OpenCode /models 로 모델을 고르면 서버가 바꿔 끼움
#   ./scripts/llm.sh stop          서버 끄기 (메모리 반환)
#   THINK=on ./scripts/llm.sh qwen36   생각(추론) 켜기 — 정확도↑ 속도↓
cd "$(dirname "$0")/.."
KEY=${1:-qwen36}
pkill -f "llama.cpp/build/bin/llama-server" 2>/dev/null && sleep 2
[ "$KEY" = stop ] && { echo "LLM 서버 종료"; exit 0; }
mkdir -p outputs
LOG=outputs/.llm_server.log
if [ "$KEY" = auto ]; then
  START=${START:-qwen36-ab} THINK=${THINK:-off} nohup ./scripts/router.sh > $LOG 2>&1 &
  SPID=$!; echo -n "자동 전환 모드(${START:-qwen36-ab}) 로딩 중"
  for i in {1..240}; do
    curl -s -m 1 http://127.0.0.1:8080/models 2>/dev/null | grep -q '"value":"loaded"' && { echo " → 준비 완료: http://127.0.0.1:8080/v1 (OpenCode /models 로 전환)"; exit 0; }
    kill -0 $SPID 2>/dev/null || { echo; tail -5 $LOG; exit 1; }
    echo -n "."; sleep 1
  done
  echo " 시간 초과 ($LOG 확인)"; exit 1
fi
LLM=$KEY THINK=${THINK:-off} nohup ./scripts/server.sh > $LOG 2>&1 &
SPID=$!
echo -n "$KEY 로딩 중"
for i in {1..240}; do
  if [ "$(curl -s -m 1 -o /dev/null -w "%{http_code}" http://127.0.0.1:8080/health)" = 200 ]; then echo " → 준비 완료: http://127.0.0.1:8080/v1"; exit 0; fi
  if ! kill -0 $SPID 2>/dev/null; then echo; tail -5 $LOG; exit 1; fi
  echo -n "."; sleep 1
done
echo " 시간 초과 ($LOG 확인)"; exit 1
