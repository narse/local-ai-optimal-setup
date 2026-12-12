#!/bin/zsh
# 무거운 GPU 작업(이미지/영상) 전에 LLM 서버를 내려 메모리 확보 (24GB 맥: 동시 실행 시 스왑 → 전부 느려짐)
# KEEP_LLM=1 이면 건너뜀
[ "$KEEP_LLM" = 1 ] && exit 0
if pgrep -f "llama.cpp/build/bin/llama-server" >/dev/null; then
  M=$(curl -s -m 1 http://127.0.0.1:8080/v1/models | /usr/bin/python3 -c 'import json,sys;print(json.load(sys.stdin)["data"][0]["id"])' 2>/dev/null)
  pkill -f "llama.cpp/build/bin/llama-server"; sleep 2
  echo "[메모리] LLM 서버(${M:-?}) 종료 → 생성 작업에 메모리 확보. 다시 켜기: ./scripts/llm.sh ${M:-qwen36}"
fi
exit 0
