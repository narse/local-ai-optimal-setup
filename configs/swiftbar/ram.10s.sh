#!/bin/bash
# <bitbar.title>RAM</bitbar.title>
# <bitbar.desc>메모리 사용량 + 로컬 AI 작업 상태 (macmon)</bitbar.desc>
# <swiftbar.hideRunInTerminal>true</swiftbar.hideRunInTerminal>
# <swiftbar.hideLastUpdated>true</swiftbar.hideLastUpdated>
# <swiftbar.hideDisablePlugin>true</swiftbar.hideDisablePlugin>
# <swiftbar.hideSwiftBar>true</swiftbar.hideSwiftBar>
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
read USED TOTAL PCT SWAP PRESS <<<"$(macmon pipe -s 1 -i 300 2>/dev/null | /usr/bin/python3 -c "
import json,sys
m=json.load(sys.stdin)['memory']; G=1024**3
print('%.1f %.0f %d %.1f %d' % (m['ram_usage']/G, m['ram_total']/G, round(100*m['ram_usage']/m['ram_total']), m['swap_usage']/G, m.get('pressure_level',0)))" 2>/dev/null)"
if [ -z "$USED" ]; then echo "| templateImage=$(~/.local/bin/tempimg "M --G")"; exit 0; fi
TXT="M ${USED}G"
# 메모리 압박(pressure) 또는 사용률로 색상: 회색 정상 / 주황 주의 / 빨강 위험
if   [ "$PRESS" -ge 2 ] || [ "$PCT" -ge 95 ]; then echo "| image=$(~/.local/bin/tempimg "$TXT" '#ff453a')"
elif [ "$PRESS" -ge 1 ] || [ "$PCT" -ge 85 ]; then echo "| image=$(~/.local/bin/tempimg "$TXT" '#ff9f0a')"
else echo "| templateImage=$(~/.local/bin/tempimg "$TXT")"; fi
echo "---"
echo "메모리 ${USED} / ${TOTAL} GB (${PCT}%)"
echo "스왑 ${SWAP} GB"
case "$PRESS" in 0) P="정상";; 1) P="주의";; *) P="위험";; esac
echo "메모리 압박: ${P}"
echo "---"
# 로컬 AI 상태
LLM=$(curl -s -m 1 http://127.0.0.1:8080/v1/models 2>/dev/null | /usr/bin/python3 -c 'import json,sys;print(json.load(sys.stdin)["data"][0]["id"])' 2>/dev/null)
if [ -n "$LLM" ]; then
  RSS=$(ps -o rss= -p "$(pgrep -f llama-server | head -1)" 2>/dev/null | awk '{printf "%.1f", $1/1048576}')
  echo "LLM 서버: ${LLM} (${RSS}GB)"
  echo "LLM 서버 끄기 | bash=/usr/bin/pkill param1=-f param2=llama-server terminal=false refresh=true"
else
  echo "LLM 서버: 꺼짐"
fi
pgrep -f mflux-generate >/dev/null && echo "이미지 생성 중"
pgrep -f "ltx-2-mlx" >/dev/null && echo "영상 생성 중"
pgrep -f cool_run.py >/dev/null && echo "온도관리 동작 중 (80°C 정지 / 74°C 재개)"
exit 0
