# 자주 쓰는 명령어 모음

프로젝트 루트(`/Users/narse/Documents/myApp/LocalAI_QWEB4-35B`)에서 실행하세요.

## 1. 웹 스튜디오 (추천)
```bash
./scripts/studio.sh
# 브라우저에서 http://127.0.0.1:8090 열기
```

## 2. Qwen4 LLM 서버 & 터미널 채팅
```bash
# 웹 채팅 + OpenAI 호환 API (http://localhost:8080)
./scripts/server.sh

# 터미널 대화
./scripts/chat.sh

# 서버 없이 단발 프롬프트 바로 날리기
./llama.cpp/build/bin/llama-cli \
  -m models/Qwen4-35B-A3B-GGUF/UD-IQ4_XS/Qwen4-35B-A3B-abliterated-UD-IQ4_XS-00001-of-00002.gguf \
  -c 4096 -ngl 24 -fa on --jinja --load-mode mmap --lazy-mode on -ot per_layer_token_embd=CPU \
  --reasoning off -st --simple-io \
  -p "여기에 프롬프트 입력"
```

## 3. 이미지 생성 (`mflux` + 실사 LoRA)
```bash
# 단발 이미지 생성
LORA=models/loras/z_image_realism.safetensors LORA_SCALE=0.75 \
  ./scripts/gen_image.sh "Realism, 35mm candid photograph, ..."

# 20장 일괄 생성 (지금 실행한 배치)
./scripts/gen_batch20.sh
```

## 4. 동영상 & 릴스 생성 (`LTX-2.3 MLX`)
```bash
# 이미지 → 동영상
IMAGE=outputs/uncensored_01.png ./scripts/gen_video.sh "She smiles and turns toward the camera"

# 스토리 → 이미지 → 동영상 원스텝
.venv/bin/python scripts/story_reel.py \
  --idea "휴양지 인피니티풀 커플 티키타카 반전 릴스" \
  --lora models/loras/z_image_realism.safetensors \
  --run-all

# 대본(멀티 씬) → 동영상
.venv/bin/python scripts/story_reel.py --script "씬1: ...
씬2: ..."
```
