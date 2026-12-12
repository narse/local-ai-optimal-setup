# 로컬 AI 최적 세팅 — 코딩 · 글쓰기 · 이미지 · 동영상

> 팬 없는 **MacBook Air M5 (24GB)** 한 대로, 인터넷·사용료·외부 검열 없이
> 코딩 비서, 글쓰기, 실사 이미지, 립싱크 영상, 한국어 음성까지 돌리는 세팅입니다.
> 모든 수치는 이 맥에서 직접 측정했습니다 (2026-12).

📖 **이북 매뉴얼**: [`docs/local_ai_ebook.html`](docs/local_ai_ebook.html) — 활용법과 최대 활용치 정리
🔌 **Orca 연결 매뉴얼**: [`docs/orca_local_llm_manual.html`](docs/orca_local_llm_manual.html)
⚖️ **상용 AI 비교**: [`docs/ai_comparison.html`](docs/ai_comparison.html) — Claude·GPT·Gemini 대비 점수와 영역별 유용도, Orca 쉬운 연결
📊 **성능 측정 보고서**: [`reports/`](reports/) — 모델·설정별 속도·메모리·온도·코딩 점수

---

## 무엇을 할 수 있나

| 영역 | 도구 | 이 맥에서의 실측 |
|---|---|---|
| **코딩** | Qwen3.6-35B-A3B · Gemma 4 26B-A4B (llama.cpp) → OpenCode / Codex / Orca | 생성 **39 tok/s**, 코드 읽기 **685 tok/s**, 코딩 테스트 5/5 |
| **글쓰기·요약·번역** | 같은 서버의 웹 채팅 / OpenAI 호환 API | A4 한 장(약 1,500자) 약 40초 |
| **이미지** | Z-Image-Turbo (mflux, 4bit) + 피부 질감 LoRA | 768×1024 한 장 **약 50초**, 메모리 10GB |
| **동영상** | LTX-2.3 Distilled (ltx-2-mlx, 4bit) — I2V, T2V, **음성 → 입 모양(a2v)** | 4초 클립 6~10분, 메모리 12GB |
| **한국어 음성** | 규칙 기반 표준 발음 변환기 + macOS 음성 | 발음 규칙 예시 80개 중 79개 정답 → 수정 후 전부 통과 |

## 핵심 설계 원칙

1. **MoE 모델 우선** — 35B 중 3B만 쓰는 구조라, 같은 크기의 dense 14B보다 빠르고 덜 뜨겁습니다.
2. **무거운 AI는 한 번에 하나** — 24GB에서는 LLM(약 18GB)과 이미지·영상(10~12GB)을 동시에 돌리면 스왑으로 모두 느려집니다. 생성 스크립트가 LLM 서버를 자동으로 내립니다(`scripts/free_llm.sh`).
3. **열은 시간으로 관리** — 팬 없는 Air라 긴 작업은 `cool_run.py`가 80°C에서 일시정지, 74°C에서 재개합니다.
4. **정확해야 하는 규칙은 코드로** — LLM에게 맡긴 발음 변환은 5문장 중 2개만 맞았습니다(나머지는 지어냄). 그래서 규칙 기반 변환기(`ko_g2p.py`)로 교체했습니다.
5. **측정해서 정한다** — 기본값은 `llm_bench.py`로 비교해 정했습니다. 예: 동시 슬롯 4→2 + `--kv-unified`(64K 공유) + mmap 끔 = 생성 +9%, 프롬프트 +11%.

## 빠른 시작

```bash
# 0) 처음 한 번: llama.cpp 빌드 + 기본 LLM / 이미지·영상 모델 / 코딩 모델 받기
./scripts/setup.sh
./scripts/setup_media.sh            # 이미지 ~5.5GB + 영상 ~19GB + 텍스트 인코더 ~7.5GB
./scripts/get_llm.sh qwen36 gemma4  # 코딩 모델 (17.7GB + 13.6GB)

# 1) 코딩·글쓰기 AI 켜기 (포트 8080, 한 번에 하나)
./scripts/llm.sh qwen36             # gemma4 | qwen36-ab | qwen4 | stop
opencode -m local/qwen36            # 또는 Orca에서 OpenCode 선택 → local/qwen36
codex --profile local               # Codex 로컬 프로필

# 2) 실사 이미지
LORA="models/loras/physioshade_zit.safetensors:0.8" WIDTH=768 HEIGHT=1024 STEPS=9 \
  ./scripts/gen_image.sh "physioshade, close-up portrait of an adult, visible skin pores, soft side lighting, 85mm"

# 3) 말하는 인물 영상 (발음 변환 → 음성 → 립싱크 → 병합, 온도 관리 포함)
./scripts/talk.sh --image person.png --crop --lines "안녕하세요, 이 도서관의 관장입니다.|편하게 둘러보세요."

# 4) 성능 측정 → reports/llm_bench_날짜.html
.venv/bin/python scripts/llm_bench.py
```

## 메뉴 막대에서 관리

SwiftBar 플러그인(`configs/swiftbar/`)을 넣으면 메뉴 막대에 세 가지가 표시됩니다.

| 표시 | 기능 |
|---|---|
| `AI qwen36` | 로컬 LLM 켜기·끄기·전환(qwen36 / gemma4 / qwen36-ab / qwen4), 작업 중 초록색 + GPU 사용률, 서버 메모리, 처리 중 요청 수 |
| `C 72° G 80°` | CPU·GPU 온도 (75°C↑ 주황, 90°C↑ 빨강) |
| `M 16.7G` | 메모리 사용량 (85%↑ 주황, 95%↑ 빨강), 스왑 |

## 내 맥 로컬 AI vs 유명 상용 AI

> 🟧 = 지금 이 맥에서 쓰고 있는 로컬 AI. 전체 표(그래픽 버전)는 [`docs/ai_comparison.html`](docs/ai_comparison.html)

### 1) 영역별 유용도

| AI | 코딩 | 글쓰기·요약·번역 | 이미지 | 영상 | 비용 | 개인정보·검열 |
|---|:-:|:-:|:-:|:-:|:-:|---|
| 🟧 **로컬 스택 (내 맥)**<br><sub>qwen36 · gemma4 · Z-Image · LTX-2.3</sub> | ★★★☆☆<br><sub>한 파일 단위 실용적</sub> | ★★★☆☆<br><sub>요약·번역 충분, 사실 확인 필요</sub> | ★★★★☆<br><sub>실사·피부 질감, 무제한</sub> | ★★☆☆☆<br><sub>4초 클립 6~10분, 립싱크</sub> | **0원** | **맥 밖으로 안 나감 · 검열 없음** |
| Claude | ★★★★★ | ★★★★★ | – | – | 구독·API | 서버 전송 · 정책 적용 |
| ChatGPT (GPT) | ★★★★★ | ★★★★★ | ★★★★☆ | ★★★★☆ | 구독·API | 서버 전송 · 정책 적용 |
| Gemini | ★★★★☆ | ★★★★★ | ★★★★☆ | ★★★★★ | 구독·API | 서버 전송 · 정책 적용 |
| Midjourney | – | – | ★★★★★ | ★★★☆☆ | 구독 | 서버 전송 · 정책 적용 |

<sub>별점은 이 맥에서의 실사용 경험과 아래 공개 점수를 바탕으로 한 판단이며 측정값이 아닙니다. 상용 서비스는 기능·요금이 자주 바뀝니다.</sub>

### 2) 코딩·지식 공개 벤치마크

| 모델 | SWE-bench Verified<br><sub>실제 버그 수정</sub> | SWE-bench Pro | Terminal-Bench 2.0<br><sub>터미널 에이전트</sub> | MCP-Atlas<br><sub>도구 사용</sub> | GPQA<br><sub>대학원 과학</sub> | HLE<br><sub>초고난도</sub> |
|---|---:|---:|---:|---:|---:|---:|
| 🟧 **Qwen3.6-35B-A3B — `qwen36` (내 맥)** | **73.4** | **49.5** | **51.5** | **62.8** | **86.0** | **21.4** |
| 🟧 **Gemma 4 26B-A4B — `gemma4` (내 맥)** | **17.4** | **13.8** | **34.2** | **50.0** | **82.3** | **8.7** |
| Claude Opus 4.7 | 87.6 | 64.3 | 69.4 | 77.3 | 94.2 | 46.9 |
| Claude Sonnet 4.6 | 79.6 | – | 59.1 | 61.3 | 74.1 | – |
| GPT-5.4 (high) | 77.2¹ | 57.7 | 75.1² | 68.1 | 92.8 | 39.8 |
| Gemini 3.1 Pro | 80.6 | 54.2 | 68.5 | 69.2 | 94.3 | 44.4 |

<sub>출처: [Qwen3.6-35B-A3B 공식 모델 카드](https://huggingface.co/Qwen/Qwen3.6-35B-A3B)(로컬 두 모델), 이를 확장해 상용 모델 공개 수치를 더한 [비교표(gist, 2026-04)](https://gist.github.com/mbijon/bf97d677f050d36f2d52b2f3fbd43f17). ¹ OpenAI 미공개, Vals.ai 독립 측정 ² OpenAI 자체 하네스. 회사마다 측정 도구가 달라 직접 비교에는 오차가 있고, Gemma 4 점수는 Qwen 측이 잰 값입니다. 2026-12 기준 최신 상용 모델과의 격차는 이보다 큽니다.</sub>

### 3) 이 맥에서 직접 잰 실사용 수치

| 항목 | 🟧 qwen36 | 🟧 gemma4 | 🟧 qwen4 | 상용 클라우드 (참고) |
|---|---:|---:|---:|---|
| 답변 쓰는 속도 | **39.3 tok/s** | 32.3 tok/s | 17.3 tok/s | 보통 50~150 tok/s (네트워크에 따라) |
| 긴 코드·문서 읽기 | **685 tok/s** | 614 tok/s | 99 tok/s | 수천 tok/s |
| 자동 채점 코딩 5문제 | 5/5 | 5/5 | 5/5 | – |
| 에이전트 도구 호출 (Orca·OpenCode) | ✅ | ✅ | ✅ | ✅ |
| 대화 길이 (기본) | 64K | 64K | 32K (최대 1M) | 200K~1M |
| 인터넷 없이 | ✅ | ✅ | ✅ | ❌ |
| 최고 온도 · 평균 전력 | 99°C · 18.7W | 98°C · 17.7W | 84°C · 12.8W | – |

### 4) 그래서 언제 로컬을 쓰나

| 상황 | 추천 | 이유 |
|---|---|---|
| 🟧 사적인 코드·문서, 회사 자료 | 로컬 `qwen36` | 데이터가 맥 밖으로 나가지 않음 |
| 🟧 반복적인 작은 코딩, 스크립트, 정규식, 설명 | 로컬 `qwen36` | 사용량 제한·요금 없음, 충분히 빠름 |
| 🟧 실사 인물 사진, 대량 이미지 | 로컬 Z-Image + PhysioShade | 무제한·무검열, 장당 약 50초 |
| 🟧 가상 인물이 말하는 짧은 영상 | 로컬 `talk.sh` | 한국어 발음 규칙 + 립싱크 |
| 🟧 인터넷 없는 곳 | 로컬 전체 | 오프라인 동작 |
| 여러 파일 설계 변경, 원인 모를 버그 | Claude 등 클라우드 | SWE-bench Pro 기준 15점 안팎 차이 |
| 사실 정확도가 중요한 긴 글, 조사 | 클라우드 + 검색 | 로컬은 사실을 지어낼 수 있음 |
| 긴 고화질 영상 | 상용 영상 AI | 로컬은 4초 클립을 이어 붙이는 방식 |

> Gemma 4는 간단한 코딩 테스트는 만점이지만 실제 저장소 버그 수정(SWE-bench) 점수가 낮습니다. **Orca 에이전트 코딩은 `qwen36`**, Gemma 4는 가벼운 대화·글쓰기용으로 쓰세요.

### 5) Orca에 로컬 AI 붙이기 — 3클릭

1. 메뉴 막대 `AI off` 클릭 → **켜기 / 전환 → qwen36** (10초 뒤 `AI qwen36`)
2. Orca 새 작업 → 에이전트 **OpenCode** 선택 → 끝. (OpenCode 기본 모델이 검열 해제판 `local/qwen36-ab`로 설정돼 있어 모델을 고를 필요 없음. 빠른 코딩은 `/models`에서 `local/qwen36`)
   - 웹 채팅(http://127.0.0.1:8080)도 아래 모델 선택에서 바꿀 수 있음. 다른 창이 답변 중일 때는 모델을 바꿀 수 없으니(한 번에 한 모델만) 끝난 뒤 바꾸기
3. 끝나면 `AI` 메뉴 → **끄기** (메모리 약 16GB 반환. 사진·영상 생성 시작 시 자동으로 꺼짐)

#### 코딩 중 모델 바꾸기 — 자동 전환 모드

메뉴 막대 `AI` → **⇄ 자동 전환 모드** (또는 `./scripts/llm.sh auto`)로 켜 두면, OpenCode(Orca 안 포함)에서 **`/models`** 로 `local/qwen36` · `local/gemma4` · `local/qwen36-ab` · `local/qwen4` 중 하나를 고르는 순간 서버가 그 모델로 바꿔 끼웁니다.

- 메모리 24GB에 맞춰 한 번에 하나만 올립니다(이전 모델은 자동으로 내려감, 메모리 약 16GB 유지).
- 처음 바꿀 때 5~15초 로딩이 있습니다. 메뉴 막대는 `AI ⇄qwen36`처럼 지금 올라간 모델을 보여 줍니다.
- 속도: qwen36 약 35 tok/s (고정 모드 39 tok/s와 비슷).
- 설정은 `scripts/router.sh`가 만듭니다(llama.cpp 라우터 모드, `--models-max 1`).
- **요청은 한 번에 하나씩** 처리합니다(기본 슬롯 1). 창 두 개에서 동시에 시키면 앞 요청이 끝난 뒤 다음 요청이 처리됩니다. 동시 처리가 필요하면 `NP=2 ./scripts/llm.sh auto`.

Codex는 Orca 설정에서 기본 인자 `--profile local`, 환경변수 `LOCAL_LLM_KEY=local`. 자세한 내용은 [`docs/orca_local_llm_manual.html`](docs/orca_local_llm_manual.html)에 있습니다.

## 설정별 측정 (2026-12-12, 생각 모드 끔, 같은 질문, 62°C 이하에서 시작)

| 구성 | 생성 tok/s | 프롬프트 tok/s | 로딩 | 코딩 5문제 | 도구 호출 | 최고 온도 |
|---|---:|---:|---:|:-:|:-:|---:|
| **qwen36 + 슬롯 2 + mmap 끔** | **39.3** | **685** | 6초 | 5/5 | ✅ | 99°C |
| qwen36 슬롯 2 | 38.7 | 673 | 10초 | 5/5 | ✅ | 98°C |
| qwen36 기본 (슬롯 4, GPU 자동) | 36.1 | 616 | 7초 | 5/5 | ✅ | 98°C |
| gemma4 (Gemma 4 26B-A4B, GPU 자동) | 32.3 | 614 | 5초 | 5/5 | ✅ | 98°C |
| gemma4 (전 레이어 GPU) | 30.7 | 607 | 2초 | 5/5 | ✅ | 95°C |
| qwen36-ab (검열해제, mradermacher i1-IQ4_XS) | 30.8 | 149 | 13초 | 5/5 | ✅ | 86°C |
| qwen4 (Qwen4-35B-A3B, NGL 24) | 17.3 | 99 | 10초 | 5/5 | ✅ | 84°C |
| qwen36 전 레이어 GPU · qwen4 GPU 자동 | ✗ GPU 메모리 한도 초과 | | | | | |
| qwen36 + MTP 추측 디코딩 | ✗ 이 GGUF에는 MTP 레이어 없음 | | | | | |

전체 표(메모리·전력·발음 변환·추가 튜닝 구성 포함)는 [`reports/`](reports/)에 있습니다.

## 피부 질감 LoRA 비교 (같은 시드)

| 순위 | 구성 | 결과 |
|---|---|---|
| 1 | PhysioShade 0.8 | 모공·요철·붉은기 가장 뚜렷 |
| 2 | Snapshot 0.55 + PhysioShade 0.5 + GrainScape 0.3 | 자연스러운 사진 느낌 |
| 3 | Snapshot 0.65 | 미세 모공 |
| ✗ | 일반 realism LoRA | 피부를 오히려 매끈하게 만듦 |

LoRA는 `scripts/gen_image.sh`에서 `LORA="a.safetensors:0.6,b.safetensors:0.4"`처럼 섞어 쓸 수 있습니다. (LoRA 파일은 저장소에 포함하지 않습니다. 출처: Hugging Face `jarod2212/PhysioShade_ZIT`, `Yuuuna/RealisticSnapshotZImageTurbo`, `Danrisi/*_UltraReal*` 등, 모두 Apache-2.0)

## 폴더 구성

```
scripts/
  llm.sh, server.sh, llm_models.sh, get_llm.sh   LLM 서버·모델 전환·다운로드
  free_llm.sh, cool_run.py                       메모리 확보 · 온도 관리
  gen_image.sh, zimage_batch.py                  이미지 (LoRA 여러 개 섞기 지원)
  gen_video.sh, gen_reel.sh, story_reel.py       영상
  talk.sh, talk_video.py                         말하는 인물(립싱크) 영상
  ko_g2p.py, tts_ko.py                           표준 발음 변환 · 한국어 TTS
  llm_bench.py                                   벤치마크 → HTML 보고서
  studio.sh, prompt_ui.py                        웹 스튜디오
configs/
  opencode/opencode.json      → ~/.config/opencode/   (local 공급자 + 모델 5종)
  codex/local.config.toml     → ~/.codex/             (codex --profile local)
  swiftbar/*.sh               → SwiftBar 플러그인 폴더 (메뉴 막대: AI 켜기·끄기·GPU 사용률, 온도, 메모리)
docs/   이북 · Orca 매뉴얼 · 상세 설정(setup_detail.md)
reports/ 성능 측정 보고서 (HTML + JSON)
```

`configs/swiftbar`의 플러그인은 [macmon](https://github.com/vladkens/macmon)과 텍스트를 메뉴 막대 이미지로 바꾸는 개인 도구 `~/.local/bin/tempimg`를 사용합니다.

## 저장소에 포함하지 않는 것

모델 파일(약 90GB), 가상환경, llama.cpp·ltx-2-mlx 소스, 생성 결과물(`outputs/`). 모두 `setup*.sh`, `get_llm.sh`로 다시 받을 수 있습니다.

## 사용 원칙

- 인물 이미지는 성인으로 명시합니다.
- 실존 인물을 닮게 하는 LoRA나 프롬프트는 쓰지 않습니다. 일관된 인물이 필요하면 시드를 고정한 가상 인물을 씁니다.
- 각 모델과 LoRA의 라이선스를 따릅니다.
