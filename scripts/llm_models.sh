# LLM 모델 목록 (server.sh, get_llm.sh 에서 source)
# 키 | HF 저장소 | 파일 | 설명
# qwen4      : 기본. Qwen4-35B-A3B 검열해제(abliterated). 일반/영상 파이프라인용
# qwen36     : 코딩 추천 1. Qwen3.6-35B-A3B (MoE 3B 활성), 17.7GB
# qwen36-ab  : 코딩 추천 1 검열해제판 (huihui abliterated, mradermacher i1), 18.7GB
# gemma4     : 코딩 추천 2(경량). Gemma 4 26B-A4B (MoE 4B 활성), 13.6GB
# gemma4-ab  : 코딩 추천 2 검열해제판 (huihui abliterated, mradermacher i1), 13.9GB
llm_info() {
  case "$1" in
    qwen36)    REPO=unsloth/Qwen3.6-35B-A3B-GGUF;                           FILE=Qwen3.6-35B-A3B-UD-IQ4_XS.gguf ;;
    qwen36-ab) REPO=mradermacher/Huihui-Qwen3.6-35B-A3B-abliterated-i1-GGUF; FILE=Huihui-Qwen3.6-35B-A3B-abliterated.i1-IQ4_XS.gguf ;;
    gemma4)    REPO=unsloth/gemma-4-26B-A4B-it-GGUF;                         FILE=gemma-4-26B-A4B-it-UD-IQ4_XS.gguf ;;
    gemma4-ab) REPO=mradermacher/Huihui-gemma-4-26B-A4B-it-abliterated-i1-GGUF; FILE=Huihui-gemma-4-26B-A4B-it-abliterated.i1-IQ4_XS.gguf ;;
    *) return 1 ;;
  esac
  LLM_PATH=models/llm/$1/$FILE
}
