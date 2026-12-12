#!/usr/bin/env python3
"""한국어 TTS — 표기를 '소리 나는 대로' 바꾼 뒤 macOS say로 읽습니다.

발음 변환: scripts/ko_g2p.py (규칙 기반, 즉시·정확). 숫자/영어/기호가 있는 줄만 LLM이 한글 읽기로 먼저 바꿉니다.
(2026-12-12 측정: LLM만으로 발음 변환 시 5문장 중 2개 정답 → 규칙 기반으로 교체)

사용법:
  .venv/bin/python scripts/tts_ko.py "우리 도서관에는 책이 많이 있습니다." -o out.wav
  .venv/bin/python scripts/tts_ko.py --file lines.txt --outdir outputs/tts   # 한 줄 = 한 파일
  옵션: --voice Yuna  --rate 175  --no-convert(발음 변환 끄기)  --show(변환 결과만 보기)
숫자/영어가 있고 LLM 서버(8080)가 꺼져 있으면 잠깐 켰다가 끝나면 끕니다.
"""
import argparse
import os
import re
import subprocess
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
API = "http://127.0.0.1:8080/v1"
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from ko_g2p import g2p  # noqa: E402

NORM_PROMPT = """너는 한국어 읽기 정규화기다. 입력 문장에서 숫자, 날짜, 단위, 영어, 기호만 한국어로 읽는 소리대로 한글로 바꾼다.
그 밖의 한글 글자, 띄어쓰기, 문장부호는 한 글자도 바꾸지 않는다. 변환된 문장만 출력한다.
예: 2025년 3월 → 이천이십오 년 삼 월 / 10시 30분 → 열 시 삼십 분 / 3층 → 삼 층 / 책 5권 → 책 다섯 권 / AI 도서관 → 에이아이 도서관 / 50% → 오십 퍼센트"""
NEEDS_LLM = re.compile(r"[0-9A-Za-z%&@#+=$€₩~/]")


def server_up():
    try:
        urllib.request.urlopen(API.replace("/v1", "") + "/health", timeout=2)
        return True
    except Exception:
        return False


def start_server():
    # 벤치 결과(2026-12-12): qwen36이 qwen4보다 2배 빠르고 발음 변환 정확도 동일 → 있으면 qwen36 사용
    llm = os.environ.get("TTS_LLM") or ("qwen36" if os.path.exists(os.path.join(ROOT, "models/llm/qwen36/Qwen3.6-35B-A3B-UD-IQ4_XS.gguf")) else "qwen4")
    env = dict(os.environ, THINK="off", LLM=llm)
    log = open(os.path.join(ROOT, "outputs/.qwen_server.log"), "w")
    p = subprocess.Popen(["./scripts/server.sh"], cwd=ROOT, env=env, stdout=log, stderr=log,
                         start_new_session=True)
    print(f"LLM 서버({llm}) 시작 중…", flush=True)
    for _ in range(300):
        if server_up():
            return p
        if p.poll() is not None:
            sys.exit("LLM 서버 시작 실패 (outputs/.qwen_server.log 확인)")
        time.sleep(1)
    sys.exit("LLM 서버 대기 시간 초과")


def normalize(client, text):
    """숫자·영어 → 한글 읽기 (LLM). 한글 부분이 바뀌면 원문 사용."""
    r = client.chat.completions.create(
        model="local",
        messages=[{"role": "system", "content": NORM_PROMPT}, {"role": "user", "content": text}],
        temperature=0.1, top_p=0.8, max_tokens=512,
        extra_body={"chat_template_kwargs": {"reasoning_effort": "off", "enable_thinking": False}},
    )
    out = (r.choices[0].message.content or "").strip().strip('"“”')
    out = out.splitlines()[0].strip() if out else ""
    if not out or NEEDS_LLM.search(out) and len(NEEDS_LLM.findall(out)) >= len(NEEDS_LLM.findall(text)):
        print(f"  (숫자/영어 정규화 실패 → 원문 사용: {out!r})", flush=True)
        return text
    return out


def speak(text, wav, voice, rate):
    aiff = wav + ".aiff"
    subprocess.run(["say", "-v", voice, "-r", str(rate), "-o", aiff, text], check=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", aiff, "-ar", "48000", "-ac", "2", wav], check=True)
    os.remove(aiff)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("text", nargs="?")
    ap.add_argument("--file")
    ap.add_argument("-o", "--out", default="outputs/tts.wav")
    ap.add_argument("--outdir")
    ap.add_argument("--voice", default=os.environ.get("VOICE", "Yuna"))
    ap.add_argument("--rate", type=int, default=int(os.environ.get("RATE", 175)))
    ap.add_argument("--no-convert", action="store_true")
    ap.add_argument("--show", action="store_true", help="음성 없이 변환 결과만 출력")
    ap.add_argument("--keep-server", action="store_true")
    a = ap.parse_args()

    lines = [l.strip() for l in open(a.file, encoding="utf-8")] if a.file else [a.text or ""]
    lines = [l for l in lines if l]
    if not lines:
        ap.error("문장을 입력하세요")

    conv = lines
    srv = None
    if not a.no_convert:
        need = [l for l in lines if NEEDS_LLM.search(l)]
        norm = {}
        if need:
            from openai import OpenAI
            if not server_up():
                srv = start_server()
            client = OpenAI(base_url=API, api_key="local")
            try:
                for l in need:
                    norm[l] = normalize(client, l)
            finally:
                if srv and not a.keep_server:
                    os.killpg(srv.pid, 15)
                    srv.wait()
                    print("LLM 서버 종료 (메모리 반환)", flush=True)
        conv = []
        for l in lines:
            c = g2p(norm.get(l, l))
            print(f"원문: {l}\n발음: {c}", flush=True)
            conv.append(c)

    if a.show:
        return
    outs = []
    for i, c in enumerate(conv, 1):
        if a.outdir:
            os.makedirs(a.outdir, exist_ok=True)
            out = os.path.join(a.outdir, f"line_{i:02d}.wav")
        else:
            out = a.out
        speak(c, out, a.voice, a.rate)
        outs.append(out)
        print(f"음성 저장: {out}", flush=True)


if __name__ == "__main__":
    os.chdir(ROOT)
    main()
