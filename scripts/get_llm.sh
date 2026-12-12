#!/bin/zsh
# 코딩용 LLM 다운로드
#   ./scripts/get_llm.sh qwen36        (일반)      ./scripts/get_llm.sh qwen36-ab  (검열해제)
#   ./scripts/get_llm.sh gemma4        (일반)      ./scripts/get_llm.sh gemma4-ab  (검열해제)
set -e
cd "$(dirname "$0")/.."
source scripts/llm_models.sh
for key in "$@"; do
  llm_info "$key" || { echo "알 수 없는 모델: $key (qwen36, qwen36-ab, gemma4, gemma4-ab)"; exit 1; }
  if [ -f "$LLM_PATH" ]; then echo "이미 있음: $LLM_PATH"; continue; fi
  echo "다운로드: $REPO / $FILE"
  mkdir -p "models/llm/$key"
  .venv/bin/python -c "
from huggingface_hub import hf_hub_download
hf_hub_download('$REPO', '$FILE', local_dir='models/llm/$key')"
  echo "완료: $LLM_PATH"
done
