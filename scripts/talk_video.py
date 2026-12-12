#!/usr/bin/env python3
"""말하는 인물 영상 (예: 도서관/박물관 관장님 설명 영상) — 전부 로컬.

  1) 인물 사진: --image 로 주거나, --person 프롬프트로 Z-Image 생성
  2) 대사: 한 줄 = 한 클립. Qwen4가 발음 규칙대로 변환 → macOS say 음성
  3) 클립마다 LTX-2.3 a2v(음성 → 입 모양) 영상 생성
  4) ffmpeg로 이어 붙이기

보통은 온도 관리와 함께 실행:  ./scripts/talk.sh --person "..." --lines lines.txt --scene "..."
"""
import argparse
import math
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
PY = ".venv/bin/python"
LTX = "video/ltx-2-mlx/.venv/bin/ltx-2-mlx"
LORA = os.environ.get("LORA", "models/loras/physioshade_zit.safetensors:0.8")

ap = argparse.ArgumentParser()
ap.add_argument("--image", help="인물 사진 (없으면 --person 으로 생성)")
ap.add_argument("--person", help="인물 사진 생성용 영문 프롬프트")
ap.add_argument("--seed", default=os.environ.get("SEED", ""))
ap.add_argument("--lines", required=True, help="대사 파일 (한 줄 = 한 클립) 또는 '|'로 구분한 문장")
ap.add_argument("--scene", default="Close-up of a person talking directly to the camera. They are speaking Korean, the mouth opens and closes clearly with each syllable, lips and jaw moving naturally in sync with the voice, teeth visible when talking. Subtle head movement, static camera, realistic",
                help="영상 동작 프롬프트(영문). smile 같은 단어는 입을 다물게 하니 피하세요. 대사는 자동으로 뒤에 붙습니다.")
ap.add_argument("--crop", action="store_true", help="인물 사진을 얼굴+어깨로 잘라 입을 크게 (립싱크 향상)")
ap.add_argument("--voice", default=os.environ.get("VOICE", "Yuna"))
ap.add_argument("--rate", default=os.environ.get("RATE", "175"))
ap.add_argument("--width", default=os.environ.get("WIDTH", "512"))
ap.add_argument("--height", default=os.environ.get("HEIGHT", "768"))
ap.add_argument("--fps", type=int, default=24)
ap.add_argument("--no-convert", action="store_true", help="발음 변환 끄기")
ap.add_argument("--out")
a = ap.parse_args()

stamp = time.strftime("%Y%m%d_%H%M%S")
D = f"outputs/talk_{stamp}"
os.makedirs(D, exist_ok=True)
out = a.out or f"{D}/final.mp4"


def run(cmd, tries=3, **kw):
    # 온도관리 일시정지 중 GPU 타임아웃(kIOGPUCommandBufferCallbackErrorTimeout)이 가끔 나므로 재시도
    for i in range(1, tries + 1):
        print("▶", " ".join(cmd)[:200], f"(시도 {i}/{tries})" if i > 1 else "", flush=True)
        if subprocess.run(cmd, **kw).returncode == 0:
            return
        time.sleep(20)  # 식히고 재시도
    sys.exit(f"실패: {' '.join(cmd)[:120]}")


# 1) 인물 사진
img = a.image
if not img:
    if not a.person:
        sys.exit("--image 또는 --person 이 필요합니다")
    img = f"{D}/person.png"
    env = dict(os.environ, OUT=img, WIDTH=a.width, HEIGHT=a.height, STEPS="9", LORA=LORA)
    if a.seed:
        env["SEED"] = str(a.seed)
    run(["./scripts/gen_image.sh", a.person], env=env)

if a.crop:
    from_img = img
    img = f"{D}/person_closeup.png"
    run(["image/.venv/bin/python", "-c",
         "import sys;from PIL import Image;im=Image.open(sys.argv[1]);w,h=im.size;cw=int(w*0.62);ch=int(cw*h/w);"
         "t=int(h*0.08);im.crop((w//2-cw//2,t,w//2+cw//2,t+ch)).resize((w,h),Image.LANCZOS).save(sys.argv[2])",
         from_img, img])

# 2) 대사 → 음성
if os.path.isfile(a.lines):
    lines_file = a.lines
else:
    lines_file = f"{D}/lines.txt"
    open(lines_file, "w", encoding="utf-8").write("\n".join(s.strip() for s in a.lines.split("|") if s.strip()))
tts = [PY, "scripts/tts_ko.py", "--file", lines_file, "--outdir", f"{D}/audio", "--voice", a.voice, "--rate", str(a.rate)]
if a.no_convert:
    tts.append("--no-convert")
run(tts)

# 3) 클립별 a2v  (LLM 서버가 켜져 있으면 내려서 메모리 확보)
subprocess.run(["./scripts/free_llm.sh"])
wavs = sorted(f for f in os.listdir(f"{D}/audio") if f.endswith(".wav") and not f.endswith("_pad.wav"))
texts = [l.strip() for l in open(lines_file, encoding="utf-8") if l.strip()]
clips = []
for idx, w in enumerate(wavs):
    wav = f"{D}/audio/{w}"
    # 클립 길이 = 음성 + 0.4초, 음성 파일은 그보다 1초 더 길게 패딩 (a2v는 오디오가 클립보다 길어야 함)
    dur = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                         "-of", "csv=p=0", wav]).strip())
    frames = 8 * math.ceil((dur + 0.4) * a.fps / 8) + 1
    padded = wav.replace(".wav", "_pad.wav")
    run(["ffmpeg", "-y", "-loglevel", "error", "-i", wav, "-af", "apad=pad_dur=1.5", padded])
    clip = f"{D}/{w.replace('.wav', '.mp4')}"
    run([LTX, "a2v", "--distilled", "--low-ram", "--model", "models/ltx-2.3-mlx-q4",
         "--prompt", a.scene + (f' They say: "{texts[idx]}"' if idx < len(texts) else ""), "--image", img, "--audio", padded,
         "-W", a.width, "-H", a.height, "-f", str(frames), "--frame-rate", str(a.fps), "-o", clip])
    clips.append(clip)

# 4) 이어 붙이기
lst = f"{D}/concat.txt"
open(lst, "w").write("".join(f"file '{os.path.abspath(c)}'\n" for c in clips))
run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst,
     "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", out])
print(f"완성: {out}", flush=True)
