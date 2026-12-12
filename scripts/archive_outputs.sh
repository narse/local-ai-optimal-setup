#!/bin/zsh
# outputs 안의 기존 결과(폴더·파일)를 outputs/archive/ 로 모읍니다.
# 제외: prompts, archive, 최근 3분 안에 바뀐 항목(지금 생성 중일 수 있음)
cd "$(dirname "$0")/.."
mkdir -p outputs/archive
setopt null_glob
n=0
for item in outputs/*; do
  base=${item:t}
  [[ "$base" == "prompts" || "$base" == "archive" ]] && continue
  [[ "$base" == *.command ]] && continue
  # 최근 3분 내 수정된 항목은 진행 중일 수 있으니 건너뜀
  if [ -n "$(/usr/bin/find "$item" -maxdepth 1 -mmin -3 2>/dev/null | head -1)" ]; then
    echo "건너뜀(진행 중일 수 있음): $base"; continue
  fi
  dest="outputs/archive/$base"
  [ -e "$dest" ] && dest="outputs/archive/${base}_$(date +%H%M%S)"
  mv "$item" "$dest" && n=$((n+1))
done
echo "기존 결과 ${n}개를 outputs/archive/ 로 정리했습니다."
