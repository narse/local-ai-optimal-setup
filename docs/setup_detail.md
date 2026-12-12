# Qwen4-35B-A3B 로컬 실행 (맥북 M5 / 24GB)

조코딩 쇼츠 「100만토큰 컨텍스트 지원하는 오픈소스 모델」에서 소개한 **Qwen4-35B-A3B**(알리바바, Apache-2.0)를
이 맥북에서 돌리는 폴더입니다.

- 35B MoE (토큰당 3B만 활성) + 20B n-gram 임베딩(engram) → 빠름
- 최대 1,048,576 토큰 컨텍스트, 이미지 입력 지원, 생각(추론) 모드 on/off
- 사용 중인 모델/양자화: `SC117/Qwen4-35B-A3B-abliterated-UD-GGUF` (`UD-IQ4_XS`, 검열 해제 버전)
  - 본체 약 20.5GB는 메모리에, engram 약 11.5GB는 SSD에서 필요할 때만 읽습니다.

## 폴더 구성

```
llama.cpp/            추론 엔진 (Metal 빌드)
models/               모델 파일
.venv/                Python 환경 (hf, openai)
scripts/setup.sh      처음 설치 (빌드 + 다운로드)
scripts/server.sh     서버 실행 (웹 채팅 + OpenAI 호환 API)
scripts/chat.sh       터미널 채팅
scripts/update.sh     llama.cpp 최신 버전으로 업데이트
examples/ask.py       Python에서 호출하는 예제
```

## 1. 웹 채팅으로 쓰기 (가장 쉬움)

```bash
cd ~/Documents/myApp/LocalAI_QWEB4-35B
./scripts/server.sh
```
처음 로딩에 수십 초 걸립니다. 그 다음 브라우저에서 **http://localhost:8080** 을 엽니다. 끌 때는 터미널에서 `Ctrl+C`를 누릅니다.

옵션은 환경변수로 줍니다:

| 예시 | 설명 |
|---|---|
| `THINK=off ./scripts/server.sh` | 생각 모드 끄기 (빠른 답변) |
| `EFFORT=xhigh ./scripts/server.sh` | 어려운 문제용 깊은 추론 (`xhigh`/`high`/`low`) |
| `CTX=131072 ./scripts/server.sh` | 컨텍스트 128K로 늘리기 (기본값 32K) |
| `VISION=1 ./scripts/server.sh` | 이미지 입력 켜기 |
| `NGL=24 ./scripts/server.sh` | Metal GPU 오프로드 레이어 수 (24GB 맥 기본값 24) |
| `PORT=9000 ./scripts/server.sh` | 포트 변경 |

## 2. 터미널에서 바로 대화

```bash
./scripts/chat.sh
```

## 3. 내 프로그램에서 API로 쓰기

서버를 켜 둔 상태에서, OpenAI API와 같은 방식으로 호출합니다.

- Base URL: `http://127.0.0.1:8080/v1`
- API Key: 아무 값 (예: `local`)
- Model: `qwen4`

```bash
.venv/bin/python examples/ask.py "파이썬으로 퀵소트 짜줘"
.venv/bin/python examples/ask.py --effort off "안녕?"
.venv/bin/python examples/ask.py --file 긴문서.txt "핵심만 5줄로 요약해줘"
```

curl 예시:
```bash
curl http://127.0.0.1:8080/v1/chat/completions -H "Content-Type: application/json" \
  -d '{"model":"qwen4","messages":[{"role":"user","content":"안녕"}]}'
```

OpenAI 호환 API를 지원하는 도구(Continue, Cline, Open WebUI, Qwen Code 등)에 위 주소를 넣으면 그대로 연동됩니다.

### 서버 없이 터미널에서 단발 프롬프트 바로 날리기 (`llama-cli`)

```bash
./llama.cpp/build/bin/llama-cli \
  -m models/Qwen4-35B-A3B-GGUF/UD-IQ4_XS/Qwen4-35B-A3B-abliterated-UD-IQ4_XS-00001-of-00002.gguf \
  -c 4096 -ngl 24 -fa on --jinja --load-mode mmap --lazy-mode on -ot per_layer_token_embd=CPU \
  --reasoning off -st --simple-io \
  -p "여기에 프롬프트 입력"
```

### 스토리·대본 프롬프트를 릴스 파이프라인에 바로 날리기

```bash
# 1) 한국어 아이디어 → 영문 프롬프트만 추출
.venv/bin/python scripts/story_reel.py --idea "해변 비키니 반전 릴스" --prompt-only

# 2) 아이디어 → 이미지 + 동영상 원스텝 생성
.venv/bin/python scripts/story_reel.py --idea "해변 비키니 반전 릴스" --lora models/loras/z_image_realism.safetensors --run-all

# 3) 대본(멀티 씬) → 동영상 생성
.venv/bin/python scripts/story_reel.py --script "씬1: ...
씬2: ..."
```

## 메모리 팁 (24GB)

- 기본 컨텍스트는 32K입니다. 이 모델은 선형 어텐션과 희소 어텐션을 섞은 구조라 KV 캐시가 작습니다. 그래도 컨텍스트를 늘리면 메모리를 더 씁니다. 다른 앱을 닫고 `CTX=131072`, `CTX=262144`처럼 조금씩 올려 보세요.
- 메모리가 부족하거나 느리면 더 작은 양자화를 쓰세요:
  ```bash
  QUANT=UD-IQ2_XS ./scripts/setup.sh
  QUANT=UD-IQ2_XS ./scripts/server.sh
  ```
- 다 쓴 양자화 폴더는 `models/Qwen4-35B-A3B-GGUF/<양자화>`를 지우면 공간이 확보됩니다.

## 권장 샘플링 값 (스크립트에 이미 적용됨)

- 생각 모드: temperature 1.0, top_p 0.95, top_k 20
- 비생각 모드: temperature 0.7, top_p 0.8, top_k 20, presence_penalty 1.5

## 4. 로컬 이미지 · 동영상 생성 (Apple Silicon MLX)

24GB 맥북에서도 클라우드 검열/비용 없이 로컬에서 이미지와 동영상을 생성할 수 있습니다.

### 웹 스튜디오로 한 번에 쓰기 (스토리 → 실사 이미지 → 동영상)

```bash
./scripts/studio.sh
```
브라우저에서 **http://127.0.0.1:8090** 을 열면 한국어 아이디어/반전 스토리를 입력해 Qwen4가 실사 프롬프트로 자동 변환하고, 이미지(`mflux` + 기본 실사 LoRA `models/loras/z_image_realism.safetensors`)와 동영상(`ltx-2-mlx`)을 차례로 생성·미리보기할 수 있습니다.
- **이미지 복붙(`Cmd+V`) 분석 & 유사 이미지 생성:** 참고 이미지를 스튜디오에 붙여넣고 **"참고 이미지 분석 → 프롬프트 추출"**을 누르면 Qwen4 비전(`llama-cli --mmproj`)이 구도·의상·조명을 분석해 프롬프트를 뽑아주며, **"참고 이미지 구도 유지(img2img)"**를 체크하면 비슷한 구도·분위기로 새로 그려줍니다.
- **대본(Script) → 멀티 씬 동영상:** 스튜디오 하단 **4. 대본(Script)** 섹션이나 CLI(`.venv/bin/python scripts/story_reel.py --script "..."`)로 여러 씬 대본을 입력하면 Qwen4가 씬별 이미지·동영상 프롬프트로 분해해 순차 생성 후 `ffmpeg`로 병합(또는 `--script-mode relay` 롱테이크)합니다.

### 모델 다운로드 (최초 1회)

```bash
./scripts/setup_media.sh          # 이미지(~5.5GB) + 동영상(~26GB) 모두 받기
./scripts/setup_media.sh image    # 이미지만 받기
./scripts/setup_media.sh video    # 동영상만 받기
```

### 이미지 생성 (`mflux` Z-Image-Turbo)

```bash
./scripts/gen_image.sh "영문 프롬프트"
# 세로 비율/해상도 지정, LoRA 적용 예시:
WIDTH=768 HEIGHT=1024 ./scripts/gen_image.sh "photorealistic portrait of an adult woman in a stylish bikini on a sunlit beach, natural lighting, 35mm"
LORA=/path/to/lora.safetensors LORA_SCALE=0.8 ./scripts/gen_image.sh "프롬프트"
```

### 동영상 생성 (`ltx-2-mlx` LTX-2.3 Distilled + Low-RAM)

```bash
# 텍스트 → 동영상
./scripts/gen_video.sh "동작 프롬프트"

# 이미지 → 동영상 (이미지 생성 후 애니메이션화)
IMAGE=outputs/img_xxx.png ./scripts/gen_video.sh "She smiles and turns toward the camera, gentle ocean breeze"

# 1단계 이미지 생성 + 2단계 동영상 변환을 한 번에:
./scripts/gen_reel.sh "이미지 프롬프트" "동영상 움직임 프롬프트"
```

결과물은 [outputs/](file:///Users/narse/Documents/myApp/LocalAI_QWEB4-35B/outputs) 폴더에 저장됩니다.
> 참고: `Qwen4` LLM 서버(`llama-server`)와 이미지/동영상 생성을 동시에 돌리면 24GB RAM이 부족할 수 있으므로, 이미지/동영상 생성 시에는 LLM 서버를 잠시 끈(`Ctrl+C`) 뒤 실행하세요.

## 참고

- 모델 카드 (검열 해제): https://huggingface.co/SC117/Qwen4-35B-A3B-abliterated-UD-GGUF
- 모델 카드 (Unsloth 원본): https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF
- 공식 원본: https://huggingface.co/Qwen/Qwen4-35B-A3B
- 실행 가이드: https://unsloth.ai/docs/models/qwen4

## 5. 코딩용 로컬 LLM · Orca 연동 · 시스템 관리 (2026-12-12 추가)

### 모델 전환 (포트 8080 하나, 한 번에 한 모델)
```bash
./scripts/llm.sh qwen36      # 코딩 추천1: Qwen3.6-35B-A3B (17.7GB)
./scripts/llm.sh gemma4      # 코딩 추천2: Gemma 4 26B-A4B (13.6GB, 경량)
./scripts/llm.sh qwen4       # 기본(검열해제) — 영상 파이프라인용
./scripts/llm.sh stop        # 끄기(메모리 반환)
THINK=on ./scripts/llm.sh qwen36   # 생각(추론) 켜기: 정확도↑ 속도↓
```
검열해제판 코딩 모델은 필요할 때 받기: `./scripts/get_llm.sh qwen36-ab` (18.7GB) / `./scripts/get_llm.sh gemma4-ab` (13.9GB) → `./scripts/llm.sh qwen36-ab`

### Orca / 코딩 에이전트 연결
- **OpenCode** (Orca에서 OpenCode 에이전트 선택): 모델 `local/qwen36`, `local/gemma4`, `local/qwen4` … (`~/.config/opencode/opencode.json`)
  - 터미널: `opencode -m local/qwen36`
- **Codex** (Orca에서 Codex 선택 시 프로필 지정): `codex --profile local` (`~/.codex/local.config.toml`, 키 환경변수 `LOCAL_LLM_KEY=local`은 ~/.zshrc에 등록됨)
- 그 밖의 OpenAI 호환 도구: Base URL `http://127.0.0.1:8080/v1`, API Key 아무 값
- 먼저 `./scripts/llm.sh <모델>`로 서버를 켜 두어야 합니다. 에이전트에서 고른 모델 이름과 상관없이 **켜져 있는 모델**이 답합니다.

### 메모리 · 발열 관리
- 메뉴 막대(SwiftBar): `C ..° G ..°`(온도) 옆 `M ..G`(메모리). 주황=주의(85%↑), 빨강=위험. 클릭하면 LLM 서버 상태/끄기, 생성 작업 상태.
- 이미지·영상 생성 스크립트는 시작 전에 LLM 서버를 자동으로 내립니다(`scripts/free_llm.sh`, 유지하려면 `KEEP_LLM=1`).
- 긴 생성 작업은 온도관리 래퍼로: `python3 scripts/cool_run.py -- <명령>` (기본 80°C 정지 / 74°C 재개, `TEMP_HIGH`/`TEMP_LOW`로 조정)

### 성능 측정 보고서
`.venv/bin/python scripts/llm_bench.py` → `reports/llm_bench_날짜.html`
