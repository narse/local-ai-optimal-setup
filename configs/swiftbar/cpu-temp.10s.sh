#!/bin/bash
# <bitbar.title>CPU Temp</bitbar.title>
# <bitbar.desc>Apple Silicon CPU/GPU 온도 (macmon)</bitbar.desc>
# <swiftbar.hideRunInTerminal>true</swiftbar.hideRunInTerminal>
# <swiftbar.hideLastUpdated>true</swiftbar.hideLastUpdated>
# <swiftbar.hideDisablePlugin>true</swiftbar.hideDisablePlugin>
# <swiftbar.hideSwiftBar>true</swiftbar.hideSwiftBar>
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
read CPU GPU <<<"$(macmon pipe -s 1 -i 300 2>/dev/null | /usr/bin/python3 -c 'import json,sys;t=json.load(sys.stdin)["temp"];print(round(t["cpu_temp_avg"]),round(t["gpu_temp_avg"]))' 2>/dev/null)"
if [ -z "$CPU" ]; then echo "| templateImage=$(~/.local/bin/tempimg "C --° G --°")"; exit 0; fi
MAX=$(( CPU > GPU ? CPU : GPU ))
TXT="C ${CPU}° G ${GPU}°"
# 글자 대신 이미지로 표시 → Thaw가 항상 같은 아이콘으로 인식(위치 유지)
if   [ "$MAX" -ge 90 ]; then echo "| image=$(~/.local/bin/tempimg "$TXT" '#ff453a')"
elif [ "$MAX" -ge 75 ]; then echo "| image=$(~/.local/bin/tempimg "$TXT" '#ff9f0a')"
else echo "| templateImage=$(~/.local/bin/tempimg "$TXT")"; fi
echo "---"
echo "CPU ${CPU}°C"
echo "GPU ${GPU}°C"
