#!/bin/bash
# <bitbar.title>Local AI</bitbar.title>
# <bitbar.desc>로컬 LLM 서버 켜기/끄기 + 사용률 (llama.cpp :8080)</bitbar.desc>
# <swiftbar.hideRunInTerminal>true</swiftbar.hideRunInTerminal>
# <swiftbar.hideLastUpdated>true</swiftbar.hideLastUpdated>
# <swiftbar.hideDisablePlugin>true</swiftbar.hideDisablePlugin>
# <swiftbar.hideSwiftBar>true</swiftbar.hideSwiftBar>
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
P="$HOME/Documents/myApp/LocalAI_QWEB4-35B"
LLM="$P/scripts/llm.sh"
IMG="$HOME/.local/bin/tempimg"
title() { if [ -x "$IMG" ]; then if [ -n "$2" ]; then echo "| image=$("$IMG" "$1" "$2")"; else echo "| templateImage=$("$IMG" "$1")"; fi; else echo "$1"; fi; }

# 상태
CODE=$(curl -s -m 1 -o /dev/null -w "%{http_code}" http://127.0.0.1:8080/health 2>/dev/null)
PID=$(pgrep -f "llama.cpp/build/bin/llama-server" | head -1)
MODEL=""; ROUTER=""; Q=""
if [ -n "$PID" ] && ps -o command= -p "$PID" | grep -q -- "--models-preset"; then
  ROUTER=1
  MODEL=$(curl -s -m 1 http://127.0.0.1:8080/models 2>/dev/null | /usr/bin/python3 -c "
import json,sys
try: print(' '.join(m['id'] for m in json.load(sys.stdin)['data'] if m['status']['value'] in ('loaded','loading')))
except Exception: pass" 2>/dev/null)
  [ -n "$MODEL" ] && Q="?model=$MODEL"
  CPID=$(pgrep -f "llama-server .*--alias" | head -1); [ -n "$CPID" ] && PID=$CPID
  [ -z "$MODEL" ] && MODEL="대기"
  CODE=200
else
  [ -n "$PID" ] && MODEL=$(ps -o command= -p "$PID" | sed -n 's/.*--alias \([^ ]*\).*/\1/p')
  [ -n "$PID" ] && [ -z "$MODEL" ] && MODEL="qwen4"
fi
read GPU RAMG <<<"$(macmon pipe -s 1 -i 300 2>/dev/null | /usr/bin/python3 -c "
import json,sys
d=json.load(sys.stdin); print(round(100*d.get('gpu_usage',[0,0])[1]), '%.1f' % (d['memory']['ram_usage']/1024**3))" 2>/dev/null)"
RSS=""
[ -n "$PID" ] && RSS=$(ps -o rss= -p "$PID" | awk '{printf "%.1f", $1/1048576}')
SLOTS=""
if [ "$CODE" = 200 ]; then
  SLOTS=$(curl -s -m 1 "http://127.0.0.1:8080/slots$Q" 2>/dev/null | /usr/bin/python3 -c "
import json,sys
try:
  s=json.load(sys.stdin); print(sum(1 for x in s if x.get('is_processing')), len(s))
except Exception: print('')" 2>/dev/null)
fi
BUSY=${SLOTS%% *}

# 메뉴 막대 제목: AI 꺼짐 / AI 로딩 / AI qwen36 GPU 80%
if [ -z "$PID" ]; then title "AI off"
elif [ "$CODE" != 200 ]; then title "AI ..." '#ff9f0a'
elif [ -n "$BUSY" ] && [ "$BUSY" -gt 0 ]; then title "AI ${MODEL} ${GPU}%" '#30d158'
elif [ -n "$ROUTER" ]; then title "AI ⇄${MODEL}"
else title "AI ${MODEL}"; fi

echo "---"
if [ -z "$PID" ]; then
  echo "로컬 AI: 꺼짐"
elif [ "$CODE" != 200 ]; then
  echo "로컬 AI: ${MODEL} 로딩 중…"
else
  if [ -n "$ROUTER" ]; then echo "로컬 AI: 자동 전환 모드 · 지금 ${MODEL}"; echo "OpenCode에서 /models 로 바꾸면 자동 교체"; else echo "로컬 AI: ${MODEL} 실행 중"; fi
  echo "서버 메모리 ${RSS}GB · 전체 ${RAMG}GB / 24GB"
  echo "GPU 사용률 ${GPU}%"
  [ -n "$SLOTS" ] && echo "처리 중 요청 ${SLOTS% *} / ${SLOTS#* } 슬롯"
  echo "주소 http://127.0.0.1:8080/v1"
fi
echo "---"
echo "켜기 / 전환"
echo "--⇄ 자동 전환 모드 (기본 qwen36-ab, /models로 선택) — 추천 | bash=$LLM param1=auto terminal=false refresh=true"
echo "-----"
echo "--qwen36 — 코딩 추천 (39 tok/s) | bash=$LLM param1=qwen36 terminal=false refresh=true"
echo "--gemma4 — 가벼움 (32 tok/s) | bash=$LLM param1=gemma4 terminal=false refresh=true"
[ -f "$P/models/llm/qwen36-ab/Huihui-Qwen3.6-35B-A3B-abliterated.i1-IQ4_XS.gguf" ] && echo "--qwen36-ab — 검열해제 | bash=$LLM param1=qwen36-ab terminal=false refresh=true"
echo "--qwen4 — 영상 파이프라인·비전 | bash=$LLM param1=qwen4 terminal=false refresh=true"
echo "--생각 모드로 qwen36 (정확도↑ 속도↓) | bash=/usr/bin/env param1=THINK=on param2=$LLM param3=qwen36 terminal=false refresh=true"
[ -n "$PID" ] && echo "끄기 (메모리 반환) | bash=$LLM param1=stop terminal=false refresh=true color=#ff453a"
echo "---"
[ "$CODE" = 200 ] && echo "웹 채팅 열기 | href=http://127.0.0.1:8080"
echo "매뉴얼 (이북) | bash=/usr/bin/open param1=$P/docs/local_ai_ebook.html terminal=false"
echo "Orca 연결 매뉴얼 | bash=/usr/bin/open param1=$P/docs/orca_local_llm_manual.html terminal=false"
echo "서버 로그 | bash=/usr/bin/open param1=-a param2=Console param3=$P/outputs/.llm_server.log terminal=false"
exit 0
