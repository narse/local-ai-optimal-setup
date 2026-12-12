#!/bin/zsh
# 자동 전환(라우터) 모드: 포트 8080 하나로 여러 모델을 이름으로 골라 씀
#   OpenCode/Orca에서 /models 로 local/qwen36 ↔ local/gemma4 … 를 고르면
#   서버가 그 모델로 자동 교체 (메모리 24GB라 한 번에 1개만 올림, 교체에 5~15초)
#   START=qwen36  처음 올려 둘 모델     THINK=on  생각 모드
cd "$(dirname "$0")/.."
source scripts/llm_models.sh
ROOT=$PWD; INI=outputs/.llm_router.ini; START=${START:-qwen36-ab}
mkdir -p outputs
{
  echo "version = 1"
  echo "[*]"
  echo "c = 65536"; echo "n-gpu-layers = auto"; echo "batch-size = 512"; echo "ubatch-size = 256"
  echo "cache-type-k = q8_0"; echo "cache-type-v = q8_0"; echo "flash-attn = on"; echo "jinja = true"
  echo "parallel = ${NP:-1}"; echo "kv-unified = true"; echo "load-mode = none"
  [ "${THINK:-off}" = off ] && echo "reasoning = off"
  for K in qwen36 qwen36-ab gemma4 gemma4-ab; do
    llm_info $K; [ -f "$LLM_PATH" ] || continue
    echo "[$K]"; echo "model = $ROOT/$LLM_PATH"
    case $K in
      gemma4*) echo "temp = 1.0"; echo "top-p = 0.95"; echo "top-k = 64"; echo "min-p = 0.0" ;;
      *)       echo "temp = 0.6"; echo "top-p = 0.95"; echo "top-k = 20"; echo "min-p = 0.0" ;;
    esac
    [ $K = $START ] && echo "load-on-startup = true"
  done
  Q4=$(ls $ROOT/models/Qwen4-35B-A3B-GGUF/UD-IQ4_XS/*-00001-of-*.gguf 2>/dev/null | head -1)
  if [ -n "$Q4" ]; then
    echo "[qwen4]"; echo "model = $Q4"; echo "c = 32768"; echo "n-gpu-layers = 24"
    echo "load-mode = mmap"; echo "lazy-mode = on"; echo "override-tensor = per_layer_token_embd=CPU"
    echo "spec-type = draft-mtp"; echo "spec-draft-n-max = 2"
    # qwen4는 OpenCode가 추론 강도(low/high/xhigh)를 보내므로 생각 모드를 켜 둠 (끄면 템플릿 충돌 오류)
    echo "reasoning = on"; echo "reasoning-effort = high"
    echo "temp = 1.0"; echo "top-p = 0.95"; echo "top-k = 20"; echo "min-p = 0.0"
    [ qwen4 = $START ] && echo "load-on-startup = true"
  fi
} > $INI
echo "자동 전환 모드: $(grep '^\[' $INI | grep -v '\*' | tr -d '[]' | tr '\n' ' ')→ http://127.0.0.1:8080/v1"
exec llama.cpp/build/bin/llama-server --models-preset $INI --models-max 1 --host 127.0.0.1 --port 8080 "$@"
