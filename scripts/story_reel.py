#!/usr/bin/env python3
"""로컬 스토리 → 실사 이미지(mflux) → 동영상(LTX-2.3 MLX) 스튜디오 & CLI.

웹 UI 실행:
  ./scripts/studio.sh
  (.venv/bin/python scripts/story_reel.py --serve --port 8090)

CLI 실행 예시:
  .venv/bin/python scripts/story_reel.py --idea "비키니 입고 해변 포즈 잡다 파도에 휩쓸리는 반전" --run-all
"""
from __future__ import annotations

import argparse
import base64
import datetime
import html
import json
import mimetypes
import os
import re
import subprocess
import sys
import tempfile
import signal
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUTPUTS_DIR = ROOT / "outputs"
IMAGE_PY = ROOT / "image/.venv/bin/mflux-generate-z-image-turbo"
LTX_BIN = ROOT / "video/ltx-2-mlx/.venv/bin/ltx-2-mlx"
LLAMA_CLI = ROOT / "llama.cpp/build/bin/llama-cli"
LLAMA_MTMD = ROOT / "llama.cpp/build/bin/llama-mtmd-cli"

SYSTEM_PROMPT = """You are a creative director specializing in ultra-realistic Instagram Reels photography and short videos.
Given a user idea (often in Korean, including funny, ironic, slice-of-life, or stylish adult beach/swimwear stories), output ONLY a valid JSON object with two English keys:
- "image_prompt": A detailed, candid, photorealistic 35mm photography prompt describing the opening scene (natural skin texture, realistic lighting, lens depth, clothing/swimwear if requested, expressive pose/setting, no CGI/plastic look). Depict adults only.
- "video_prompt": A detailed motion and story-beat prompt describing how that exact image comes alive over 4 seconds (natural movement, camera motion, facial expression shift, or comedic/ironic twist).
Do not include markdown code fences or extra commentary. Output pure JSON only."""

STATE_LOCK = threading.Lock()
JOB_STATE: dict[str, object] = {
    "running": False,
    "step": "대기 중",
    "progress": 0,
    "log": "",
    "last_image": "",
    "last_video": "",
    "error": "",
    "started_at": 0.0,
    "finished_at": 0.0,
    "kind": "",
}

CURRENT_PROC: subprocess.Popen | None = None
CANCEL_EVENT = threading.Event()


class JobCancelled(RuntimeError):
    pass


def run_streaming(cmd: list[str], env: dict[str, str] | None = None,
                  prog_base: int | None = None, prog_span: int = 0) -> int:
    """하위 프로세스를 실행하며 로그/진행률을 갱신. 취소 시 프로세스 그룹 전체 종료."""
    global CURRENT_PROC
    if CANCEL_EVENT.is_set():
        raise JobCancelled("사용자가 작업을 취소했습니다.")
    proc = subprocess.Popen(
        cmd, cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, start_new_session=True,
    )
    CURRENT_PROC = proc
    try:
        assert proc.stdout is not None
        for line in proc.stdout:
            append_log(line)
            if prog_base is not None:
                parse_line_progress(line, prog_base, prog_span)
        rc = proc.wait()
    finally:
        CURRENT_PROC = None
    if CANCEL_EVENT.is_set():
        raise JobCancelled("사용자가 작업을 취소했습니다.")
    return rc


def cancel_current_job() -> bool:
    with STATE_LOCK:
        running = bool(JOB_STATE["running"])
    if not running:
        return False
    CANCEL_EVENT.set()
    proc = CURRENT_PROC
    if proc is not None and proc.poll() is None:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            proc.terminate()
    return True


def qwen_server_up() -> bool:
    try:
        with urllib.request.urlopen("http://127.0.0.1:8080/health", timeout=0.6) as r:
            return r.status == 200
    except Exception:
        return False


def find_qwen_model() -> Path | None:
    models_dir = ROOT / "models/Qwen4-35B-A3B-GGUF"
    if not models_dir.exists():
        return None
    for p in sorted(models_dir.glob("*/*-00001-of-*.gguf")):
        if not (p.parent / f"{p.name}.aria2").exists():
            return p
    return None


def find_mmproj() -> Path | None:
    models_dir = ROOT / "models/Qwen4-35B-A3B-GGUF"
    for name in ("mmproj-BF16.gguf", "mmproj-F16.gguf"):
        p = models_dir / name
        if p.exists():
            return p
    return None


SCRIPT_SYSTEM_PROMPT = """You are a short-form video director for ultra-realistic Instagram Reels.
Convert the user's Korean script/dialogue into a JSON array of 2 to 4 sequential scenes.
Keep character appearance, outfit/swimwear, and setting consistent across every scene. Depict adults only.
Each element in the JSON array MUST have:
- "title": short Korean label (e.g. "씬 1: 도발")
- "image_prompt": detailed candid 35mm photography prompt for that scene's opening frame (start with "Realism, ")
- "video_prompt": detailed 4-second motion + natural audio/laughter/ambient sound prompt for that scene (if dialogue is in the script, convey the reaction, lip movement, and emotion naturally)
Output pure JSON array ONLY, no markdown fences."""


def strip_llama_noise(raw: str) -> str:
    cleaned = raw.replace("\r\n", "\n")
    if "Assistant:\n" in cleaned:
        cleaned = cleaned.split("Assistant:\n", 1)[1]
    cleaned = re.sub(r"<think>.*?</think>", "", cleaned, flags=re.DOTALL)
    cleaned = re.sub(r"\n\[ Prompt:.*$", "", cleaned, flags=re.DOTALL)
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned.strip(), flags=re.IGNORECASE)
    return cleaned.strip()


def call_qwen(system_prompt: str, user_msg: str, max_tokens: int = 500,
              temp: float = 0.8, image_path: Path | None = None) -> str:
    # 1) 실행 중인 llama-server 우선 사용
    try:
        if image_path is not None:
            mime = mimetypes.guess_type(str(image_path))[0] or "image/png"
            b64 = base64.b64encode(image_path.read_bytes()).decode("ascii")
            user_content: object = [
                {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
                {"type": "text", "text": user_msg},
            ]
        else:
            user_content = user_msg
        req = urllib.request.Request(
            "http://127.0.0.1:8080/v1/chat/completions",
            data=json.dumps(
                {
                    "model": "qwen4",
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_content},
                    ],
                    "temperature": temp,
                    "max_tokens": max_tokens,
                    "chat_template_kwargs": {"reasoning_effort": "off"},
                }
            ).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": "Bearer local"},
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return data["choices"][0]["message"]["content"]
    except Exception:
        pass

    # 2) 서버가 꺼져 있으면 24GB 맥 안전 설정(-ngl 24)으로 단발 실행 후 즉시 메모리 해제
    model_path = find_qwen_model()
    if not model_path or not LLAMA_CLI.exists():
        return ""

    with tempfile.NamedTemporaryFile(suffix=".txt", delete=False) as tf:
        out_file = Path(tf.name)

    cmd = [
        str(LLAMA_CLI),
        "-m", str(model_path),
        "-c", "4096",
        "-ngl", "24",
        "-b", "512",
        "-ub", "256",
        "-ctk", "q8_0",
        "-ctv", "q8_0",
        "-fa", "on",
        "--jinja",
        "--load-mode", "mmap",
        "--lazy-mode", "on",
        "-ot", "per_layer_token_embd=CPU",
        "-n", str(max_tokens),
        "--temp", str(temp),
        "--reasoning", "off",
        "-st",
        "--no-display-prompt",
        "--simple-io",
        "-o", str(out_file),
        "-sys", system_prompt,
        "-p", user_msg,
    ]

    if image_path is not None:
        mmproj_path = find_mmproj()
        if not mmproj_path:
            out_file.unlink(missing_ok=True)
            return ""
        cmd += ["--mmproj", str(mmproj_path), "--image", str(image_path)]

    try:
        timeout_sec = 240 if image_path is not None else 180
        res = subprocess.run(
            cmd,
            cwd=ROOT,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=timeout_sec,
        )
        if res.returncode != 0:
            return ""
        file_out = out_file.read_text(encoding="utf-8", errors="replace") if out_file.exists() else ""
        return file_out if file_out.strip() else res.stdout
    finally:
        out_file.unlink(missing_ok=True)


def analyze_image_with_qwen(image_rel: str, note: str = "") -> dict[str, str]:
    img_path = (ROOT / image_rel).resolve()
    if not img_path.is_file():
        raise RuntimeError(f"참고 이미지를 찾을 수 없습니다: {image_rel}")

    prompt_text = (
        "Analyze this reference image carefully and output ONLY a valid JSON object with two English keys:\n"
        '- "image_prompt": A detailed 35mm photorealistic prompt starting with "Realism, " describing the subject (adults only), pose, outfit/swimwear, expression, lighting, camera angle, background, and aesthetic so an image generator can recreate a similar realistic photo.\n'
        '- "video_prompt": A natural 4-second motion prompt continuing from this image.\n'
        + (f"Additional user adjustment: {note}\n" if note else "")
        + "Output pure JSON only."
    )
    raw = call_qwen(SYSTEM_PROMPT, prompt_text, max_tokens=900, temp=0.6, image_path=img_path)
    return parse_json_prompts(raw, note or "similar realistic portrait")


def parse_json_prompts(raw: str, fallback_idea: str) -> dict[str, str]:
    cleaned = strip_llama_noise(raw)
    m = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
    if m:
        try:
            obj = json.loads(m.group(0))
            img_p = str(obj.get("image_prompt", "")).strip()
            vid_p = str(obj.get("video_prompt", "")).strip()
            if img_p and vid_p:
                return {"image_prompt": img_p, "video_prompt": vid_p}
        except json.JSONDecodeError:
            pass
    return {
        "image_prompt": (
            f"Realism, candid 35mm realistic photograph, {fallback_idea}, natural sunlight, "
            "authentic skin texture, shallow depth of field, high detail, Instagram aesthetic"
        ),
        "video_prompt": (
            f"Natural realistic motion continuing the scene: {fallback_idea}, "
            "subtle handheld camera movement, expressive reaction, smooth 24fps film look"
        ),
    }


def generate_random_idea_with_qwen(theme: int = 1) -> str:
    theme_desc = {
        1: "커플 티키타카 릴스 (리조트/풀빌라/해변에서 성인 커플이 장난치다 웃음이 터지는 실사 상황)",
        2: "아이러니·코믹 반전 릴스 (해변/요트/풀장에서 완벽한 포즈를 잡다 예상치 못한 해프닝이 벌어지는 실사 상황)",
        3: "인스타 비키니/에디토리얼 화보 릴스 (한국·러시아·브라질·유럽 등 다양한 국적의 성인 여성 모델이 휴양지·도심에서 찍는 35mm 실사 화보)",
    }.get(theme, "재미있고 아이러니한 성인 실사 릴스")
    sys_p = "You are a creative Korean short-form video writer. Output ONLY 1-2 natural Korean sentences describing a vivid, realistic Instagram Reels scene (adults only). No quotes, no labels, no extra text."
    raw = call_qwen(sys_p, f"주제: {theme_desc}\n매번 색다른 장소, 의상, 표정, 반전 디테일로 새로운 한국어 줄거리를 한 문단(1~2문장)으로 써줘.", max_tokens=180, temp=0.95)
    cleaned = strip_llama_noise(raw)
    return cleaned if len(cleaned) >= 10 else ""
def generate_prompts_with_qwen(idea: str, style: str = "realistic") -> dict[str, str]:
    style_hint = {
        "reels": "Focus on a stylish vertical Instagram Reels look, natural candid beauty, sunny outdoor/resort lighting.",
        "cinematic": "Focus on cinematic 35mm film color grading, dramatic composition, natural realism.",
        "realistic": "Focus on ultra-realistic candid photography that looks completely real.",
    }.get(style, "")
    user_msg = (
        f"Idea: {idea}\nStyle note: {style_hint}\n"
        'Start "image_prompt" with "Realism, " for maximum photorealistic texture.'
    ).strip()
    raw = call_qwen(SYSTEM_PROMPT, user_msg, max_tokens=900, temp=0.8)
    return parse_json_prompts(raw, idea)


def parse_json_scenes(raw: str, script_text: str) -> list[dict[str, str]]:
    cleaned = strip_llama_noise(raw)
    m = re.search(r"\[.*\]", cleaned, flags=re.DOTALL)
    if m:
        try:
            arr = json.loads(m.group(0))
            scenes = []
            for idx, item in enumerate(arr[:5], 1):
                if isinstance(item, dict) and item.get("image_prompt") and item.get("video_prompt"):
                    scenes.append(
                        {
                            "title": str(item.get("title", f"씬 {idx}")),
                            "image_prompt": str(item["image_prompt"]).strip(),
                            "video_prompt": str(item["video_prompt"]).strip(),
                        }
                    )
            if scenes:
                return scenes
        except json.JSONDecodeError:
            pass

    lines = [ln.strip() for ln in script_text.splitlines() if ln.strip()] or [script_text.strip()]
    return [
        {
            "title": f"씬 {i}",
            "image_prompt": f"Realism, candid 35mm photograph, {ln}, natural lighting, authentic skin texture",
            "video_prompt": f"Natural realistic motion and reaction: {ln}, handheld camera, ambient sound",
        }
        for i, ln in enumerate(lines[:4], 1)
    ]


def generate_script_scenes_with_qwen(script_text: str, style: str = "ironic") -> list[dict[str, str]]:
    user_msg = f"Style: {style}\nScript:\n{script_text.strip()}"
    raw = call_qwen(SCRIPT_SYSTEM_PROMPT, user_msg, max_tokens=1400, temp=0.75)
    return parse_json_scenes(raw, script_text)


def append_log(text: str) -> None:
    with STATE_LOCK:
        prev = str(JOB_STATE["log"])
        JOB_STATE["log"] = (prev + text)[-12000:]


def set_progress(pct: int) -> None:
    with STATE_LOCK:
        JOB_STATE["progress"] = max(0, min(100, int(pct)))


def parse_line_progress(line: str, base: int, span: int) -> None:
    m_pct = re.search(r"(\d{1,3})%", line)
    if m_pct:
        frac = min(1.0, int(m_pct.group(1)) / 100.0)
        set_progress(base + int(span * frac))
        return
    m_step = re.search(r"\b(\d+)\s*/\s*(\d+)\b", line)
    if m_step:
        cur, tot = int(m_step.group(1)), int(m_step.group(2))
        if 0 < cur <= tot:
            set_progress(base + int(span * (cur / tot)))


def run_image_gen(prompt: str, width: int = 768, height: int = 1024, steps: int = 9,
                  seed: str = "", lora: str = "", lora_scale: str = "0.8",
                  ref_image: str = "", img_strength: str = "0.6",
                  prog_base: int = 20, prog_span: int = 75) -> Path:
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = OUTPUTS_DIR / f"img_{stamp}.png"

    env = os.environ.copy()
    env["WIDTH"] = str(width)
    env["HEIGHT"] = str(height)
    env["STEPS"] = str(steps)
    env["OUT"] = str(out_path)
    if seed:
        env["SEED"] = str(seed)
    if ref_image:
        env["IMAGE"] = ref_image
        env["STRENGTH"] = str(img_strength or "0.6")
    if lora:
        env["LORA"] = lora
        env["LORA_SCALE"] = str(lora_scale or "0.8")

    rc = run_streaming([str(ROOT / "scripts/gen_image.sh"), prompt], env, prog_base, prog_span)
    if rc != 0 or not out_path.exists():
        raise RuntimeError(f"이미지 생성 실패 (exit={rc})")
    return out_path


def run_video_gen(prompt: str, image_path: str = "", width: int = 512, height: int = 768,
                  frames: int = 97, fps: int = 24, seed: str = "", lora: str = "",
                  lora_scale: str = "1.0",
                  prog_base: int = 15, prog_span: int = 80) -> Path:
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = OUTPUTS_DIR / f"vid_{stamp}.mp4"

    env = os.environ.copy()
    env["WIDTH"] = str(width)
    env["HEIGHT"] = str(height)
    env["FRAMES"] = str(frames)
    env["FPS"] = str(fps)
    env["OUT"] = str(out_path)
    if image_path:
        env["IMAGE"] = image_path
    if seed:
        env["SEED"] = str(seed)
    if lora:
        env["LORA"] = lora
        env["LORA_SCALE"] = str(lora_scale or "1.0")

    rc = run_streaming([str(ROOT / "scripts/gen_video.sh"), prompt], env, prog_base, prog_span)
    if rc != 0 or not out_path.exists():
        raise RuntimeError(f"동영상 생성 실패 (exit={rc})")
    return out_path


def concat_videos_ffmpeg(clips: list[Path], out_path: Path) -> Path:
    list_file = OUTPUTS_DIR / f".concat_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
    list_file.write_text("".join(f"file '{c.resolve()}'\n" for c in clips), encoding="utf-8")
    try:
        res = subprocess.run(
            ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(list_file), "-c", "copy", str(out_path)],
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            subprocess.run(
                [
                    "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(list_file),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(out_path),
                ],
                check=True,
                capture_output=True,
                text=True,
            )
    finally:
        list_file.unlink(missing_ok=True)
    return out_path


def run_script_video(scenes: list[dict[str, str]], mode: str = "multi",
                     img_w: int = 768, img_h: int = 1024, img_steps: int = 9,
                     vid_w: int = 512, vid_h: int = 768, frames: int = 97,
                     lora: str = "", lora_scale: str = "0.75") -> Path:
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    final_out = OUTPUTS_DIR / f"script_{stamp}.mp4"

    if mode == "relay":
        model_dir = ROOT / "models/ltx-2.3-mlx-q4"
        if not model_dir.exists():
            subprocess.run([str(ROOT / "scripts/setup_media.sh"), "video"], cwd=ROOT, check=True)
        seg_sec = max(2, round(frames / 24))
        total_frames = max(49, len(scenes) * seg_sec * 24 + 1)
        cmd = [
            str(LTX_BIN), "generate",
            "--model", str(model_dir),
            "--distilled", "--low-ram",
            "--prompt", scenes[0]["video_prompt"],
            "-W", str(vid_w), "-H", str(vid_h),
            "-f", str(total_frames), "--frame-rate", "24",
            "-o", str(final_out),
        ]
        for sc in scenes:
            cmd += ["--segment", sc["video_prompt"]]
        append_log(f"[Prompt Relay] {len(scenes)}개 씬 연속 생성 시작...\n")
        rc = run_streaming(cmd, None, 10, 85)
        if rc != 0 or not final_out.exists():
            raise RuntimeError(f"대본 릴레이 동영상 생성 실패 (exit={rc})")
        return final_out

    clips: list[Path] = []
    for i, sc in enumerate(scenes, 1):
        n = len(scenes)
        seg = 90 / n
        base = int(5 + seg * (i - 1))
        with STATE_LOCK:
            JOB_STATE["step"] = f"대본 씬 {i}/{n} 이미지 생성 중..."
        append_log(f"\n=== {sc.get('title', f'씬 {i}')} ===\n[Image] {sc['image_prompt']}\n")
        img_p = run_image_gen(
            sc["image_prompt"], width=img_w, height=img_h, steps=img_steps,
            lora=lora, lora_scale=lora_scale,
            prog_base=base, prog_span=int(seg * 0.3),
        )
        with STATE_LOCK:
            JOB_STATE["last_image"] = img_p.name
            JOB_STATE["step"] = f"대본 씬 {i}/{len(scenes)} 동영상 생성 중..."
        append_log(f"[Video] {sc['video_prompt']}\n")
        vid_p = run_video_gen(
            sc["video_prompt"], image_path=str(img_p.relative_to(ROOT)),
            width=vid_w, height=vid_h, frames=frames,
            prog_base=base + int(seg * 0.3), prog_span=int(seg * 0.7),
        )
        clips.append(vid_p)

    with STATE_LOCK:
        JOB_STATE["step"] = "ffmpeg로 씬 영상 병합 중..."
    return concat_videos_ffmpeg(clips, final_out)


def list_outputs() -> list[dict[str, object]]:
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    items = []
    for p in sorted(OUTPUTS_DIR.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True):
        if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".mp4"}:
            items.append(
                {
                    "name": p.name,
                    "type": "video" if p.suffix.lower() == ".mp4" else "image",
                    "size_mb": round(p.stat().st_size / (1024 * 1024), 2),
                }
            )
    return items[:40]


HTML_PAGE = r"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>Local AI Media Studio</title>
<style>
  :root { --bg:#0e1117; --card:#161b22; --border:#30363d; --text:#e6edf3; --muted:#8b949e; --accent:#3b82f6; --ok:#10b981; --warn:#fbbf24; --err:#f87171; --input:#0d1117; }
  * { box-sizing:border-box; }
  body { margin:0; font-family:-apple-system,BlinkMacSystemFont,"Apple SD Gothic Neo",sans-serif; background:var(--bg); color:var(--text); font-size:13px; }
  header { max-width:1280px; margin:0 auto; padding:16px 20px 0; display:flex; align-items:center; justify-content:space-between; gap:12px; flex-wrap:wrap; }
  header h1 { font-size:18px; margin:0; }
  header .sub { font-size:12px; color:var(--muted); margin-top:2px; }
  .badges { display:flex; gap:6px; flex-wrap:wrap; }
  .badge { font-size:11px; padding:4px 9px; border-radius:999px; border:1px solid var(--border); color:var(--muted); background:#0d1117; }
  .badge.on { color:#a7f3d0; border-color:#065f46; }
  .badge.off { color:#fde68a; border-color:#78350f; }
  .wrap { max-width:1280px; margin:0 auto; padding:14px 20px 100px; display:grid; grid-template-columns:minmax(0,1.15fr) minmax(0,0.85fr); gap:16px; align-items:start; }
  @media (max-width:980px){ .wrap{ grid-template-columns:1fr; } aside{ position:static !important; max-height:none !important; } }
  .card { background:var(--card); border:1px solid var(--border); border-radius:12px; padding:16px; }
  .col { display:flex; flex-direction:column; gap:14px; min-width:0; }
  h2 { font-size:14px; margin:0 0 8px; color:#93c5fd; display:flex; align-items:center; gap:8px; }
  h2 .num { display:inline-flex; width:20px; height:20px; border-radius:50%; background:#1e3a8a; color:#bfdbfe; font-size:11px; align-items:center; justify-content:center; }
  .hint { font-size:11px; color:var(--muted); margin:4px 0 0; line-height:1.5; }
  .section + .section { margin-top:16px; padding-top:14px; border-top:1px solid var(--border); }
  label { display:block; font-size:12px; color:var(--muted); margin:10px 0 4px; }
  textarea, input, select { width:100%; background:var(--input); color:var(--text); border:1px solid var(--border); border-radius:8px; padding:8px 10px; font-size:13px; font-family:inherit; }
  textarea:focus, input:focus, select:focus { outline:none; border-color:var(--accent); box-shadow:0 0 0 2px rgba(59,130,246,.25); }
  textarea { resize:vertical; min-height:64px; line-height:1.45; }
  input[type=checkbox], input[type=range] { width:auto; padding:0; }
  .row { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:8px; }
  .row2 { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:8px; }
  button { background:#21262d; color:var(--text); border:1px solid var(--border); border-radius:8px; padding:8px 12px; font-size:13px; cursor:pointer; font-weight:600; font-family:inherit; }
  button:hover:not(:disabled) { border-color:#58a6ff; }
  button.primary { background:var(--accent); border-color:var(--accent); color:#fff; }
  button.ok { background:var(--ok); border-color:var(--ok); color:#042f2e; }
  button.danger { background:#3f1d1d; border-color:#7f1d1d; color:#fecaca; }
  button.ghost { background:transparent; }
  button.sm { font-size:11px; padding:5px 9px; }
  button:disabled { opacity:.45; cursor:not-allowed; }
  .chips { display:flex; flex-wrap:wrap; gap:6px; }
  .chip { font-size:11px; padding:5px 10px; border-radius:999px; background:#1f2937; border:1px solid #374151; font-weight:500; }
  .chip.rand { background:#312e81; border-color:#6366f1; color:#e0e7ff; }
  .chip.sample { background:#064e3b; border-color:#10b981; color:#d1fae5; }
  .chip.on { background:#1e3a8a; border-color:#3b82f6; color:#dbeafe; }
  .chip-label { font-size:11px; color:var(--muted); margin:8px 0 4px; }
  .tabs { display:flex; gap:4px; background:#0d1117; border:1px solid var(--border); border-radius:10px; padding:4px; margin-bottom:14px; }
  .tab { flex:1; background:transparent; border:none; padding:9px; border-radius:7px; color:var(--muted); }
  .tab.active { background:#21262d; color:var(--text); box-shadow:0 0 0 1px var(--border); }
  .inline { display:flex; gap:8px; align-items:center; }
  .inline > .grow { flex:1; min-width:0; }
  .ref { display:flex; gap:10px; align-items:stretch; }
  .drop { flex:1; border:1px dashed #4b5563; border-radius:8px; padding:10px; text-align:center; font-size:12px; color:#9ca3af; cursor:pointer; display:flex; flex-direction:column; justify-content:center; min-height:84px; }
  .drop.over { border-color:var(--accent); background:rgba(59,130,246,.08); }
  .refthumb { width:84px; height:84px; border-radius:8px; border:1px solid var(--border); background:#000; object-fit:cover; display:none; }
  .refthumb.show { display:block; }
  .refpath { font-size:11px; color:var(--muted); word-break:break-all; }
  details.settings summary { cursor:pointer; list-style:none; display:flex; justify-content:space-between; align-items:center; gap:8px; }
  details.settings summary::-webkit-details-marker { display:none; }
  details.settings summary .sum { font-size:11px; color:var(--muted); font-weight:400; }
  details.settings summary h2 { margin:0; }
  details.settings[open] summary { margin-bottom:6px; }
  .actionbar { position:sticky; bottom:0; z-index:5; background:rgba(14,17,23,.92); backdrop-filter:blur(6px); border:1px solid var(--border); border-radius:12px; padding:10px; display:flex; gap:8px; flex-wrap:wrap; align-items:center; }
  .actionbar .main { flex:1; min-width:200px; padding:11px; font-size:14px; }
  .kbd { font-size:10px; color:var(--muted); font-weight:400; margin-left:4px; }
  aside { position:sticky; top:12px; max-height:calc(100vh - 24px); overflow:auto; }
  .status { display:flex; justify-content:space-between; align-items:center; gap:8px; }
  .status .txt { font-size:13px; font-weight:600; }
  .status .txt.err { color:var(--err); }
  .status .txt.done { color:#6ee7b7; }
  .elapsed { font-size:11px; color:var(--muted); font-variant-numeric:tabular-nums; }
  .bar { width:100%; height:8px; background:#0d1117; border:1px solid var(--border); border-radius:999px; overflow:hidden; margin:8px 0 10px; }
  .bar > div { width:0%; height:100%; background:linear-gradient(90deg,#3b82f6,#10b981); transition:width .25s ease; }
  .bar.busy > div { background-size:200% 100%; animation:flow 1.6s linear infinite; background-image:linear-gradient(90deg,#3b82f6,#10b981,#3b82f6); }
  @keyframes flow { from { background-position:200% 0; } to { background-position:0 0; } }
  .preview { min-height:120px; background:#000; border-radius:8px; display:flex; align-items:center; justify-content:center; color:#4b5563; font-size:12px; overflow:hidden; }
  .preview img, .preview video { width:100%; max-height:52vh; object-fit:contain; display:block; }
  .pactions { display:flex; flex-wrap:wrap; gap:6px; margin-top:8px; }
  .pname { font-size:11px; color:var(--muted); margin-top:6px; word-break:break-all; }
  details.log summary { cursor:pointer; font-size:12px; color:var(--muted); margin-top:12px; }
  .logbox { background:#090c10; border:1px solid var(--border); border-radius:8px; padding:10px; font-family:ui-monospace,Menlo,monospace; font-size:11px; height:160px; overflow:auto; white-space:pre-wrap; margin-top:6px; color:#a5d6ff; }
  .ghead { display:flex; justify-content:space-between; align-items:center; margin-top:16px; gap:8px; flex-wrap:wrap; }
  .gallery { display:grid; grid-template-columns:repeat(auto-fill,minmax(104px,1fr)); gap:8px; margin-top:8px; }
  .gitem { border:1px solid var(--border); border-radius:8px; padding:3px; background:#0d1117; font-size:10px; color:var(--muted); text-align:center; cursor:pointer; position:relative; }
  .gitem:hover { border-color:#58a6ff; }
  .gitem.sel { border-color:var(--accent); box-shadow:0 0 0 1px var(--accent); }
  .gitem img, .gitem video { width:100%; height:100px; object-fit:cover; border-radius:6px; display:block; pointer-events:none; }
  .gitem .nm { overflow:hidden; text-overflow:ellipsis; white-space:nowrap; padding:3px 2px 1px; }
  .gitem .tag { position:absolute; top:6px; left:6px; background:rgba(0,0,0,.7); color:#fff; font-size:9px; padding:1px 5px; border-radius:4px; }
  .scene { border:1px solid var(--border); border-radius:10px; padding:10px; background:#0d1117; margin-top:8px; }
  .scene .shead { display:flex; gap:8px; align-items:center; }
  .scene textarea { min-height:52px; font-size:12px; }
  .scene label { margin-top:6px; }
  .empty { font-size:12px; color:var(--muted); text-align:center; padding:14px; border:1px dashed var(--border); border-radius:8px; margin-top:8px; }
  .warn { font-size:11px; color:var(--warn); margin-top:8px; }
  .toasts { position:fixed; right:16px; bottom:16px; display:flex; flex-direction:column; gap:8px; z-index:50; }
  .toast { background:#1f2937; border:1px solid #374151; border-left:4px solid var(--accent); padding:10px 14px; border-radius:8px; font-size:12px; max-width:340px; box-shadow:0 6px 20px rgba(0,0,0,.4); animation:in .2s ease; }
  .toast.err { border-left-color:var(--err); }
  .toast.ok { border-left-color:var(--ok); }
  @keyframes in { from { opacity:0; transform:translateY(6px); } to { opacity:1; transform:none; } }
  .range { display:flex; align-items:center; gap:8px; }
  .range input[type=range] { flex:1; accent-color:var(--accent); }
  .range output { font-variant-numeric:tabular-nums; font-size:12px; min-width:34px; text-align:right; }
  .hidden { display:none !important; }
</style>
</head>
<body>
<header>
  <div>
    <h1>Local AI 실사 이미지 · 동영상 스튜디오</h1>
    <div class="sub">mflux Z-Image-Turbo + LTX-2.3 MLX · Qwen4 스토리 디렉터</div>
  </div>
  <div class="badges">
    <span class="badge" id="bQwen" title="꺼져 있으면 Qwen4를 필요할 때만 단발 실행합니다 (조금 느림)">Qwen4 서버 확인 중…</span>
    <span class="badge" id="bVideo">동영상 모델 확인 중…</span>
  </div>
</header>

<div class="wrap">
  <div class="col">
    <div class="card">
      <div class="tabs">
        <button class="tab active" data-tab="story">스토리 → 릴스 (단일 컷)</button>
        <button class="tab" data-tab="script">대본 → 멀티 씬 동영상</button>
      </div>

      <!-- ===== 스토리 탭 ===== -->
      <div id="panel-story">
        <div class="section">
          <h2><span class="num">1</span>아이디어 / 스토리 (한국어 OK)</h2>
          <div class="chip-label">프리셋 — 클릭하면 아이디어 칸이 채워집니다</div>
          <div class="chips">
            <button class="chip" onclick="setPreset('couple_tiki')">커플 티키타카 릴스</button>
            <button class="chip" onclick="setPreset('ironic_beach')">아이러니 해변 반전</button>
            <button class="chip" onclick="setPreset('reels_bikini')">인스타 비키니 실사 릴스</button>
            <button class="chip" onclick="setPreset('cafe_twist')">카페 일상 코믹 반전</button>
            <button class="chip" onclick="setPreset('city_night')">시네마틱 야경 화보</button>
            <button class="chip rand" onclick="setRandomEditorial()">🎲 랜덤 화보 (나라별)</button>
          </div>
          <div class="chip-label">원클릭 샘플 — Qwen4가 줄거리를 새로 지어 사진+영상까지 바로 생성합니다</div>
          <div class="chips">
            <button class="chip sample" onclick="runSample(1)">▶ 샘플 1 커플</button>
            <button class="chip sample" onclick="runSample(2)">▶ 샘플 2 반전</button>
            <button class="chip sample" onclick="runSample(3)">▶ 샘플 3 화보</button>
          </div>
          <label for="idea">아이디어</label>
          <textarea id="idea" data-persist placeholder="예: 화창한 휴양지 비치에서 비키니 입은 모델이 완벽한 인스타 포즈를 잡는데, 뒤에서 갈매기가 아이스크림을 낚아채서 어이없어하는 실사 릴스">여름 휴양지 풀빌라/해변에서 글래머러스하고 스타일리시한 미녀와 잘생긴 남자친구가 장난치며 티키타카하다가 서로 웃음이 터지는 자연스러운 실사 커플 릴스</textarea>
          <div class="inline" style="margin-top:8px;">
            <select id="style" data-persist class="grow" title="분위기/스타일">
              <option value="ironic">분위기: 아이러니 · 코믹 반전</option>
              <option value="reels">분위기: 인스타 실사 릴스</option>
              <option value="realistic">분위기: 초실사 일상 사진</option>
              <option value="cinematic">분위기: 시네마틱 화보</option>
            </select>
            <button onclick="expandPrompts()" id="btnExpand">✨ 프롬프트 변환</button>
          </div>
          <p class="hint">변환 없이 바로 생성해도 됩니다 — 아래 프롬프트가 비어 있으면 자동으로 변환합니다.</p>
        </div>

        <div class="section">
          <h2><span class="num">2</span>기준 이미지 <span style="font-weight:400;color:var(--muted);font-size:11px;">(선택)</span></h2>
          <div class="ref">
            <img id="refThumb" class="refthumb" alt="" />
            <div class="drop" id="dropZone" tabindex="0">
              <div><b>Cmd+V 붙여넣기</b> · 클릭 · 드래그</div>
              <div class="refpath" id="refLabel">비어 있음 → 동영상은 텍스트만으로 생성</div>
              <input id="filePick" type="file" accept="image/*" style="display:none" />
            </div>
          </div>
          <input id="refImage" type="hidden" data-persist value="" />
          <div class="inline" style="margin-top:8px;flex-wrap:wrap;">
            <button class="sm" onclick="analyzeRef()" id="btnAnalyze">🔍 이 이미지 분석 → 프롬프트 추출</button>
            <button class="sm ghost" onclick="setRef('')" id="btnClearRef">지우기</button>
          </div>
          <label style="display:flex;align-items:center;gap:6px;color:var(--text);margin-top:10px;">
            <input type="checkbox" id="useImg2Img" data-persist /> 이미지 생성 시 이 구도 유지 (img2img)
          </label>
          <div class="range" id="strengthRow">
            <span class="hint" style="margin:0;">원본 유지도</span>
            <input type="range" id="imgStrength" data-persist min="0.1" max="0.95" step="0.05" value="0.60" />
            <output id="imgStrengthOut">0.60</output>
          </div>
          <p class="hint">기준 이미지는 ① 분석 ② img2img ③ <b>동영상의 첫 프레임</b>으로 쓰입니다. 이미지를 생성하면 그 결과가 자동으로 기준 이미지가 됩니다.</p>
        </div>

        <div class="section">
          <h2><span class="num">3</span>프롬프트 (영문, 직접 수정 가능)</h2>
          <label for="imgPrompt">이미지 프롬프트</label>
          <textarea id="imgPrompt" data-persist placeholder="비워두면 아이디어로 자동 생성">Realism, candid 35mm film photograph at a sunlit tropical resort infinity pool, glamorous Korean woman in a sleek black bikini playfully teasing her boyfriend in navy swim trunks, natural skin texture, warm golden hour rim light, shallow depth of field, Instagram Reels aesthetic</textarea>
          <label for="vidPrompt">동영상 움직임 / 반전 프롬프트</label>
          <textarea id="vidPrompt" data-persist placeholder="비워두면 아이디어로 자동 생성">Natural 4-second handheld 35mm motion: she playfully splashes water at her boyfriend, he laughs and steps back losing balance, splashing into the pool as she bursts into genuine laughter, ambient pool audio</textarea>
          <div class="inline" style="margin-top:6px;">
            <button class="sm ghost" onclick="clearPrompts()">프롬프트 비우기</button>
          </div>
        </div>
      </div>

      <!-- ===== 대본 탭 ===== -->
      <div id="panel-script" class="hidden">
        <div class="section">
          <h2><span class="num">1</span>대본 입력</h2>
          <div class="chips"><button class="chip" onclick="setScriptPreset()">커플 티키타카 대본 예시</button></div>
          <textarea id="scriptText" data-persist style="min-height:100px;margin-top:8px;" placeholder="씬1: ...&#10;씬2: ...&#10;씬3: ...">씬1: 휴양지 인피니티풀 옆에서 블랙 비키니 차림의 미녀 모델이 남자친구에게 장난스럽게 미소 짓는다. "오빠, 오늘 사진 잘 찍어줘!"
씬2: 남자친구가 열정적으로 각도를 잡다가 뒤로 한 발 헛디뎌 수영장에 첨벙 빠진다.
씬3: 모델이 깜짝 놀랐다가 곧바로 어이없어하며 배꼽 잡고 폭소한다.</textarea>
          <div class="inline" style="margin-top:8px;">
            <select id="scriptMode" data-persist class="grow">
              <option value="multi">씬별 이미지→동영상 후 자동 병합 (추천)</option>
              <option value="relay">단일 롱테이크 릴레이 (--segment)</option>
            </select>
            <button onclick="parseScript()" id="btnParseScript">✨ 씬 분해</button>
          </div>
          <p class="hint">분위기는 스토리 탭의 설정을 따릅니다. 씬 분해 없이 바로 생성해도 자동으로 분해합니다.</p>
        </div>
        <div class="section">
          <h2><span class="num">2</span>씬 확인 · 수정</h2>
          <div id="sceneList"></div>
          <div class="inline" style="margin-top:8px;">
            <button class="sm" onclick="addScene()">+ 씬 추가</button>
            <button class="sm ghost" onclick="setScenes([])">모두 지우기</button>
          </div>
          <textarea id="scriptScenesJson" class="hidden"></textarea>
        </div>
      </div>
    </div>

    <div class="card">
      <details class="settings" id="settingsBox">
        <summary><h2>⚙️ 생성 설정</h2><span class="sum" id="settingsSum"></span></summary>
        <div class="chip-label">화면 비율 (이미지 / 영상 크기 함께 설정)</div>
        <div class="chips" id="aspectChips">
          <button class="chip" data-aspect="768,1024,512,768">세로 3:4 · 기본</button>
          <button class="chip" data-aspect="576,1024,448,768">세로 9:16 릴스</button>
          <button class="chip" data-aspect="1024,1024,640,640">정사각 1:1</button>
          <button class="chip" data-aspect="1024,576,768,448">가로 16:9</button>
        </div>
        <div class="row">
          <div><label>이미지 가로</label><input id="imgW" data-persist type="number" value="768" step="64" /></div>
          <div><label>이미지 세로</label><input id="imgH" data-persist type="number" value="1024" step="64" /></div>
          <div><label>이미지 스텝 (높을수록 정밀·느림)</label><input id="imgSteps" data-persist type="number" value="15" min="4" max="40" /></div>
        </div>
        <div class="row">
          <div><label>영상 가로</label><input id="vidW" data-persist type="number" value="512" step="32" /></div>
          <div><label>영상 세로</label><input id="vidH" data-persist type="number" value="768" step="32" /></div>
          <div><label>영상 길이</label>
            <select id="vidFrames" data-persist>
              <option value="49">약 2초 (49프레임)</option>
              <option value="73">약 3초 (73프레임)</option>
              <option value="97" selected>약 4초 (97프레임)</option>
              <option value="121">약 5초 (121프레임) · 메모리↑</option>
            </select>
          </div>
        </div>
        <div class="row2">
          <div><label>LoRA 경로 (비우면 미사용)</label><input id="lora" data-persist value="models/loras/z_image_realism.safetensors" /></div>
          <div><label>LoRA 강도</label>
            <div class="range"><input type="range" id="loraScale" data-persist min="0" max="1.5" step="0.05" value="1.00" /><output id="loraScaleOut">1.00</output></div>
          </div>
        </div>
        <div class="inline" style="margin-top:10px;">
          <button class="sm ghost" onclick="resetAll()">모든 입력 기본값으로 되돌리기</button>
        </div>
      </details>
      <div class="warn">※ 24GB 맥: 이미지/동영상 생성 중에는 Qwen4 서버(llama-server)를 꺼두는 것을 권장합니다.</div>
    </div>

    <div class="actionbar" id="bar-story">
      <button onclick="runAction('image')" id="btnImg">🖼 이미지만</button>
      <button onclick="runAction('video')" id="btnVid">🎬 동영상만</button>
      <button class="ok main" onclick="runAction('reel')" id="btnReel">▶ 이미지 → 동영상 원스텝<span class="kbd">⌘↵</span></button>
    </div>
    <div class="actionbar hidden" id="bar-script">
      <button class="ok main" onclick="runAction('script')" id="btnScript">▶ 대본으로 동영상 생성<span class="kbd">⌘↵</span></button>
    </div>
  </div>

  <aside class="card">
    <div class="status">
      <div><div class="txt" id="statusTxt">대기 중</div><div class="elapsed" id="elapsed"></div></div>
      <button class="sm danger hidden" id="btnCancel" onclick="cancelJob()">■ 중지</button>
    </div>
    <div class="bar" id="bar"><div id="progBar"></div></div>
    <div class="preview" id="preview">결과가 여기에 표시됩니다</div>
    <div class="pname" id="pname"></div>
    <div class="pactions" id="pactions"></div>
    <details class="log" id="logDetails">
      <summary>진행 로그</summary>
      <div class="logbox" id="logBox"></div>
    </details>
    <div class="ghead">
      <h2 style="margin:0;">생성된 파일 <span style="font-weight:400;color:var(--muted);font-size:11px;">(최근 40개)</span></h2>
      <div class="chips" id="gFilter">
        <button class="chip sm on" data-f="all">전체</button>
        <button class="chip sm" data-f="image">이미지</button>
        <button class="chip sm" data-f="video">영상</button>
        <button class="chip sm" onclick="reveal('')" title="Finder에서 outputs 폴더 열기">📂 폴더</button>
      </div>
    </div>
    <div class="gallery" id="gallery"></div>
  </aside>
</div>
<div class="toasts" id="toasts"></div>

<script>
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fileUrl = (name) => '/outputs/' + encodeURIComponent(name);

function toast(msg, kind) {
  const t = document.createElement('div');
  t.className = 'toast ' + (kind || '');
  t.textContent = msg;
  $('toasts').appendChild(t);
  setTimeout(() => t.remove(), kind === 'err' ? 6000 : 3500);
}

async function api(path, body) {
  const res = await fetch(path, body === undefined ? {} : {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)
  });
  let d = {};
  try { d = await res.json(); } catch (_) {}
  if (!res.ok) throw new Error(d.error || ('요청 실패 (' + res.status + ')'));
  return d;
}

async function busyButton(btn, label, fn) {
  const old = btn.innerHTML;
  btn.disabled = true; btn.textContent = label;
  try { return await fn(); }
  catch (e) { toast(e.message || String(e), 'err'); }
  finally { btn.disabled = false; btn.innerHTML = old; }
}

/* ---------- 입력값 자동 저장 ---------- */
const STORE_KEY = 'studio.inputs.v2';
const DEFAULTS = {};
document.querySelectorAll('[data-persist]').forEach(el => {
  DEFAULTS[el.id] = el.type === 'checkbox' ? el.checked : el.value;
});
function saveInputs() {
  const o = {};
  document.querySelectorAll('[data-persist]').forEach(el => { o[el.id] = el.type === 'checkbox' ? el.checked : el.value; });
  o.__scenes = scenes; o.__tab = currentTab;
  try { localStorage.setItem(STORE_KEY, JSON.stringify(o)); } catch (_) {}
}
function loadInputs() {
  let o = null;
  try { o = JSON.parse(localStorage.getItem(STORE_KEY) || 'null'); } catch (_) {}
  if (!o) return;
  document.querySelectorAll('[data-persist]').forEach(el => {
    if (!(el.id in o)) return;
    if (el.type === 'checkbox') el.checked = !!o[el.id]; else el.value = o[el.id];
  });
  if (Array.isArray(o.__scenes)) scenes = o.__scenes;
  if (o.__tab) currentTab = o.__tab;
}
function resetAll() {
  if (!confirmInline('resetAll')) return;
  localStorage.removeItem(STORE_KEY);
  Object.entries(DEFAULTS).forEach(([id, v]) => { const el = $(id); if (el.type === 'checkbox') el.checked = v; else el.value = v; });
  setScenes([]); setRef(''); syncUi(); toast('기본값으로 되돌렸습니다.', 'ok');
}
const pendingConfirm = {};
function confirmInline(key) {
  if (pendingConfirm[key]) { delete pendingConfirm[key]; return true; }
  pendingConfirm[key] = true;
  setTimeout(() => delete pendingConfirm[key], 3000);
  toast('한 번 더 누르면 실행됩니다.');
  return false;
}
document.addEventListener('input', (e) => { if (e.target.closest('[data-persist], .scene')) { syncUi(); saveInputs(); } });
document.addEventListener('change', (e) => { if (e.target.closest('[data-persist]')) { syncUi(); saveInputs(); } });

function syncUi() {
  $('imgStrengthOut').textContent = Number($('imgStrength').value).toFixed(2);
  $('loraScaleOut').textContent = Number($('loraScale').value).toFixed(2);
  $('strengthRow').style.opacity = $('useImg2Img').checked ? 1 : .4;
  const sec = Math.round((+$('vidFrames').value - 1) / 24);
  $('settingsSum').textContent = `이미지 ${$('imgW').value}×${$('imgH').value} · ${$('imgSteps').value}스텝 · 영상 ${$('vidW').value}×${$('vidH').value} · ${sec}초 · LoRA ${$('lora').value ? Number($('loraScale').value).toFixed(2) : '끔'}`;
  const key = [$('imgW').value, $('imgH').value, $('vidW').value, $('vidH').value].join(',');
  document.querySelectorAll('#aspectChips .chip').forEach(c => c.classList.toggle('on', c.dataset.aspect === key));
  renderRef();
}
document.querySelectorAll('#aspectChips .chip').forEach(c => c.onclick = () => {
  const [a, b, x, y] = c.dataset.aspect.split(',');
  $('imgW').value = a; $('imgH').value = b; $('vidW').value = x; $('vidH').value = y;
  syncUi(); saveInputs();
});

/* ---------- 탭 ---------- */
let currentTab = 'story';
function showTab(t) {
  currentTab = t;
  document.querySelectorAll('.tab').forEach(b => b.classList.toggle('active', b.dataset.tab === t));
  $('panel-story').classList.toggle('hidden', t !== 'story');
  $('panel-script').classList.toggle('hidden', t !== 'script');
  $('bar-story').classList.toggle('hidden', t !== 'story');
  $('bar-script').classList.toggle('hidden', t !== 'script');
  saveInputs();
}
document.querySelectorAll('.tab').forEach(b => b.onclick = () => showTab(b.dataset.tab));

/* ---------- 프리셋 ---------- */
const PRESETS = {
  couple_tiki: { idea: "여름 휴양지 풀빌라/해변에서 글래머러스하고 스타일리시한 미녀와 잘생긴 남자친구가 장난치며 티키타카하다가 서로 웃음이 터지는 자연스러운 실사 커플 릴스", style: "ironic" },
  ironic_beach: { idea: "화창한 트로피컬 해변에서 비키니 차림의 성인 모델이 완벽한 인스타 포즈를 잡고 있는데, 뒤에서 파도가 예상보다 크게 덮쳐 깜짝 놀라며 웃는 아이러니한 실사 릴스", style: "ironic" },
  reels_bikini: { idea: "햇살 가득한 리조트 수영장 앞에서 세련된 비키니와 린넨 셔츠를 걸친 성인 여성 모델의 자연스러운 35mm 실사 화보 릴스", style: "reels" },
  cafe_twist: { idea: "분위기 좋은 야외 카페에서 멋진 표정으로 커피를 들려다가 컵이 비어 있어서 어이없어하는 반전 일상 실사 영상", style: "ironic" },
  city_night: { idea: "네온사인이 빛나는 서울 밤거리에서 세련된 재킷을 입고 뒤돌아보는 영화 같은 실사 인물 영상", style: "cinematic" }
};
function setIdea(text, style) {
  $('idea').value = text; if (style) $('style').value = style;
  $('idea').focus(); saveInputs();
  toast('아이디어를 채웠습니다. 프롬프트 변환 또는 바로 생성하세요.');
}
function setPreset(k) { setIdea(PRESETS[k].idea, PRESETS[k].style); }
const EDITORIAL_RANDOMS = [
  "러시아(슬라브) 계통의 늘씬하고 글래머러스한 성인 여성 모델이 지중해 요트 갑판 위에서 과감한 블랙 컷아웃 모노키니를 입고 강렬한 직사광선과 로우앵글로 카메라를 응시하는 하이패션 에디토리얼 화보",
  "한국인 글래머러스한 성인 여성 모델이 발리 럭셔리 풀빌라 인피니티풀에서 젖은 마이크로 화이트 비키니와 글로시한 피부, 선셋 역광과 드라마틱한 그림자 속에서 포즈를 취하는 35mm 매거진 화보",
  "브라질 리우 해변의 탄탄하고 글래머러스한 성인 여성 모델이 대담한 트로피컬 스트링 비키니를 입고 젖은 모래 위에서 강한 플래시 직광을 받으며 뒤돌아보는 고대비 에디토리얼 화보",
  "프랑스 파리 부티크 호텔 발코니에서 세련된 성인 여성 모델이 시스루 블랙 레이스 란제리와 오픈 실크 로브만 걸치고 에펠탑 야경을 배경으로 도발적으로 포즈를 취하는 35mm 필름 화보",
  "이탈리아 아말피 해안 절벽 리조트에서 글래머러스한 성인 여성 모델이 깊은 플런지 넥 레드 수영복을 입고 강한 지중해 햇살과 선명한 그림자 아래 대담하게 포즈를 취하는 하이패션 화보",
  "일본 도쿄 비 내리는 신주쿠 네온 골목에서 스타일리시한 성인 여성 모델이 크롭 레더 재킷 아래 과감한 시스루 메쉬 탑을 입고 젖은 아스팔트 반사광 속에서 강렬하게 서 있는 시네마틱 화보",
  "스웨덴 스톡홀름의 미니멀한 로프트에서 금발의 성인 여성 모델이 화이트 레이스 브라렛과 버튼 푼 데님만 입고 창가 자연광과 강한 명암 대비 속에서 포즈를 취하는 모던 란제리 화보",
  "스페인 이비자 나이트 풀에서 구릿빛 피부의 성인 여성 모델이 메탈릭 골드 마이크로 비키니를 입고 수중 조명과 플래시 속에서 젖은 머릿결을 쓸어 올리는 강렬한 럭셔리 화보"
];
function setRandomEditorial() {
  setIdea(EDITORIAL_RANDOMS[Math.floor(Math.random() * EDITORIAL_RANDOMS.length)], 'cinematic');
}
const SAMPLE_POOLS = {
  1: [
    "여름 휴양지 풀빌라에서 글래머러스한 미녀와 잘생긴 남자친구가 장난치며 티키타카하다가 남자친구가 실수로 풀장에 빠져서 둘 다 빵 터지는 실사 릴스",
    "리조트 인피니티풀에서 블랙 비키니 모델이 남자친구에게 물장난을 치다 남자친구가 선글라스를 물에 빠뜨려 당황하는 코믹 실사 릴스",
    "해변가 카페에서 커플이 서로 사진 찍어주며 티키타카하다가 바람에 모자가 날아가 쫓아가는 유쾌한 실사 릴스"
  ],
  2: [
    "화창한 트로피컬 해변에서 비키니 모델이 완벽한 인스타 포즈를 잡고 있는데, 뒤에서 파도가 예상보다 크게 덮쳐 깜짝 놀라며 웃는 아이러니한 실사 릴스",
    "럭셔리 요트 위에서 화보 포즈를 잡던 모델이 갑판이 흔들려 샴페인 잔을 쏟을 뻔하고 어이없어하며 웃는 반전 실사 릴스",
    "야외 루프탑 수영장에서 완벽한 릴스 워킹을 하다가 튜브에 걸려 휘청하며 웃음이 터지는 코믹 반전 실사 릴스"
  ],
  3: [
    "햇살 가득한 리조트 수영장 앞에서 세련된 비키니와 린넨 셔츠를 걸친 성인 여성 모델의 자연스러운 35mm 실사 화보 릴스",
    "발리 선셋 비치에서 골든아워 역광을 받으며 젖은 머릿결로 카메라를 바라보는 글래머러스한 모델의 매거진 화보 릴스",
    "지중해 해안 절벽 풀에서 하이엔드 수영복을 입고 여유롭게 미소 짓는 스타일리시한 성인 여성 모델의 35mm 실사 릴스"
  ]
};
async function runSample(n) {
  if (lastStatus.running) return toast('이미 생성 작업이 실행 중입니다.', 'err');
  const pool = SAMPLE_POOLS[n] || SAMPLE_POOLS[1];
  const fallbackPick = pool[Math.floor(Math.random() * pool.length)];
  setStatusText('Qwen4가 새 샘플 줄거리 창작 중…');
  $('bar').classList.add('busy'); $('progBar').style.width = '3%';
  let idea = fallbackPick;
  try {
    const d = await api('/api/random_idea', { theme: n });
    if (d.idea && d.idea.trim()) idea = d.idea.trim();
  } catch (_) {}
  $('idea').value = idea;
  $('style').value = n === 3 ? 'reels' : 'ironic';
  $('imgPrompt').value = ''; $('vidPrompt').value = '';
  saveInputs();
  runAction('reel');
}
function clearPrompts() { $('imgPrompt').value = ''; $('vidPrompt').value = ''; saveInputs(); }

/* ---------- 기준 이미지 ---------- */
function setRef(path) { $('refImage').value = path || ''; renderRef(); saveInputs(); }
function renderRef() {
  const p = $('refImage').value.trim();
  const th = $('refThumb');
  if (p) {
    const name = p.replace(/^outputs\//, '');
    const src = p.startsWith('outputs/') ? fileUrl(name) : '';
    if (src && th.dataset.src !== src) { th.src = src; th.dataset.src = src; }
    th.classList.toggle('show', !!src);
    $('refLabel').textContent = p;
  } else {
    th.classList.remove('show'); th.dataset.src = '';
    $('refLabel').textContent = '비어 있음 → 동영상은 텍스트만으로 생성';
  }
  $('btnClearRef').disabled = !p;
}
$('refThumb').onerror = () => { $('refThumb').classList.remove('show'); };
async function uploadFile(file) {
  if (!file) return;
  if (!file.type.startsWith('image/')) return toast('이미지 파일만 넣을 수 있습니다.', 'err');
  const reader = new FileReader();
  reader.onload = async () => {
    try {
      const d = await api('/api/upload', { dataUrl: reader.result, name: file.name || 'paste.png' });
      setRef(d.path);
      showMedia(d.name, 'image');
      refreshStatus();
      toast('기준 이미지로 등록했습니다.', 'ok');
    } catch (e) { toast(e.message, 'err'); }
  };
  reader.readAsDataURL(file);
}
$('filePick').onchange = (e) => { uploadFile(e.target.files[0]); e.target.value = ''; };
window.addEventListener('paste', (e) => {
  for (const it of ((e.clipboardData || {}).items || [])) {
    if (it.type.startsWith('image/')) { e.preventDefault(); uploadFile(it.getAsFile()); break; }
  }
});
const dz = $('dropZone');
dz.onclick = () => $('filePick').click();
dz.onkeydown = (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); $('filePick').click(); } };
dz.addEventListener('dragover', (e) => { e.preventDefault(); dz.classList.add('over'); });
dz.addEventListener('dragleave', () => dz.classList.remove('over'));
dz.addEventListener('drop', (e) => {
  e.preventDefault(); dz.classList.remove('over');
  if (e.dataTransfer.files[0]) uploadFile(e.dataTransfer.files[0]);
});
async function analyzeRef() {
  const ref = $('refImage').value.trim();
  if (!ref) return toast('먼저 이미지를 붙여넣거나(Cmd+V) 선택해 주세요.', 'err');
  await busyButton($('btnAnalyze'), 'Qwen4 이미지 분석 중… (최대 몇 분)', async () => {
    const d = await api('/api/analyze', { refImage: ref, note: $('idea').value.trim() });
    $('imgPrompt').value = d.image_prompt || ''; $('vidPrompt').value = d.video_prompt || '';
    saveInputs(); toast('프롬프트를 추출했습니다.', 'ok');
  });
}

/* ---------- 대본 씬 편집 ---------- */
let scenes = [];
function setScenes(arr) { scenes = Array.isArray(arr) ? arr : []; renderScenes(); saveInputs(); }
function renderScenes() {
  const box = $('sceneList');
  if (!scenes.length) {
    box.innerHTML = '<div class="empty">아직 씬이 없습니다. “씬 분해”를 누르거나 바로 생성하면 자동으로 나눕니다.</div>';
  } else {
    box.innerHTML = scenes.map((s, i) => `
      <div class="scene" data-i="${i}">
        <div class="shead">
          <input data-k="title" value="${esc(s.title || ('씬 ' + (i + 1)))}" />
          <button class="sm ghost" data-act="up" ${i === 0 ? 'disabled' : ''} title="위로">↑</button>
          <button class="sm ghost" data-act="down" ${i === scenes.length - 1 ? 'disabled' : ''} title="아래로">↓</button>
          <button class="sm danger" data-act="del" title="삭제">✕</button>
        </div>
        <label>이미지 프롬프트</label><textarea data-k="image_prompt">${esc(s.image_prompt || '')}</textarea>
        <label>동영상 프롬프트</label><textarea data-k="video_prompt">${esc(s.video_prompt || '')}</textarea>
      </div>`).join('');
  }
  $('scriptScenesJson').value = scenes.length ? JSON.stringify(scenes) : '';
}
$('sceneList').addEventListener('input', (e) => {
  const card = e.target.closest('.scene'); const k = e.target.dataset.k;
  if (!card || !k) return;
  scenes[+card.dataset.i][k] = e.target.value;
  $('scriptScenesJson').value = JSON.stringify(scenes);
});
$('sceneList').addEventListener('click', (e) => {
  const act = e.target.dataset.act; if (!act) return;
  const i = +e.target.closest('.scene').dataset.i;
  if (act === 'del') scenes.splice(i, 1);
  if (act === 'up' && i > 0) [scenes[i - 1], scenes[i]] = [scenes[i], scenes[i - 1]];
  if (act === 'down' && i < scenes.length - 1) [scenes[i + 1], scenes[i]] = [scenes[i], scenes[i + 1]];
  setScenes(scenes);
});
function addScene() { scenes.push({ title: '씬 ' + (scenes.length + 1), image_prompt: 'Realism, ', video_prompt: '' }); setScenes(scenes); }
function setScriptPreset() {
  $('scriptText').value = [
    '씬1: 휴양지 인피니티풀 옆에서 블랙 비키니 차림의 미녀 모델이 남자친구에게 장난스럽게 미소 짓는다. "오빠, 오늘 사진 잘 찍어줘!"',
    '씬2: 남자친구가 열정적으로 각도를 잡다가 뒤로 한 발 헛디뎌 수영장에 첨벙 빠진다.',
    '씬3: 모델이 깜짝 놀랐다가 곧바로 어이없어하며 배꼽 잡고 폭소한다.'
  ].join('\n');
  setScenes([]);
}
async function parseScript() {
  const txt = $('scriptText').value.trim();
  if (!txt) return toast('대본을 입력해 주세요.', 'err');
  await busyButton($('btnParseScript'), 'Qwen4 대본 분석 중…', async () => {
    const d = await api('/api/script_parse', { script: txt, style: $('style').value });
    setScenes(d.scenes || []);
    toast(`${scenes.length}개 씬으로 나눴습니다. 필요하면 수정하세요.`, 'ok');
  });
}
async function expandPrompts() {
  const idea = $('idea').value.trim();
  if (!idea) return toast('아이디어 또는 스토리를 입력해 주세요.', 'err');
  await busyButton($('btnExpand'), 'Qwen4 변환 중…', async () => {
    const d = await api('/api/expand', { idea, style: $('style').value });
    $('imgPrompt').value = d.image_prompt || ''; $('vidPrompt').value = d.video_prompt || '';
    saveInputs(); toast('프롬프트를 채웠습니다.', 'ok');
  });
}

/* ---------- 실행 ---------- */
async function runAction(kind) {
  if (lastStatus.running) return toast('이미 생성 작업이 실행 중입니다.', 'err');
  if (kind === 'video' && !$('refImage').value.trim()) toast('기준 이미지가 없어 텍스트→동영상으로 생성합니다.');
  const payload = {
    kind,
    idea: $('idea').value.trim(),
    style: $('style').value,
    imgPrompt: $('imgPrompt').value.trim(),
    vidPrompt: $('vidPrompt').value.trim(),
    imgW: +$('imgW').value, imgH: +$('imgH').value, imgSteps: +$('imgSteps').value,
    vidW: +$('vidW').value, vidH: +$('vidH').value, vidFrames: +$('vidFrames').value,
    refImage: $('refImage').value.trim(),
    useImg2Img: $('useImg2Img').checked,
    imgStrength: Number($('imgStrength').value).toFixed(2),
    lora: $('lora').value.trim(),
    loraScale: Number($('loraScale').value).toFixed(2),
    scriptText: $('scriptText').value.trim(),
    scriptMode: $('scriptMode').value,
    scriptScenesJson: $('scriptScenesJson').value.trim(),
  };
  try {
    await api('/api/run', payload);
    previewLocked = false;
    $('logDetails').open = true;
  } catch (e) { toast(e.message, 'err'); }
  refreshStatus();
}
async function cancelJob() {
  try { await api('/api/cancel', {}); toast('중지 요청을 보냈습니다.'); } catch (e) { toast(e.message, 'err'); }
  refreshStatus();
}
document.addEventListener('keydown', (e) => {
  if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') { e.preventDefault(); runAction(currentTab === 'script' ? 'script' : 'reel'); }
});

/* ---------- 미리보기 ---------- */
let currentPreview = '', previewLocked = false;
function showMedia(name, type, fromUser) {
  if (fromUser) previewLocked = true;
  const key = type + ':' + name;
  if (key === currentPreview) return;
  currentPreview = key;
  const p = $('preview');
  p.innerHTML = type === 'video'
    ? `<video src="${fileUrl(name)}" controls autoplay loop playsinline></video>`
    : `<img src="${fileUrl(name)}" alt="" />`;
  $('pname').textContent = name;
  const acts = [];
  if (type === 'image') {
    acts.push(`<button class="sm primary" data-pa="ref">🎬 이 이미지로 동영상 기준 설정</button>`);
    acts.push(`<button class="sm" data-pa="i2i">🧩 구도 유지(img2img) 참고로</button>`);
  }
  acts.push(`<a href="${fileUrl(name)}" download="${esc(name)}"><button class="sm">⬇ 저장</button></a>`);
  acts.push(`<a href="${fileUrl(name)}" target="_blank" rel="noopener"><button class="sm">↗ 새 탭</button></a>`);
  acts.push(`<button class="sm" data-pa="reveal">📂 Finder</button>`);
  const pa = $('pactions');
  pa.innerHTML = acts.join('');
  pa.dataset.name = name;
  document.querySelectorAll('.gitem').forEach(g => g.classList.toggle('sel', g.dataset.name === name));
}
$('pactions').addEventListener('click', (e) => {
  const b = e.target.closest('[data-pa]'); if (!b) return;
  const name = $('pactions').dataset.name;
  if (b.dataset.pa === 'ref') { setRef('outputs/' + name); toast('동영상 기준 이미지로 설정했습니다. “동영상만”을 누르세요.', 'ok'); }
  if (b.dataset.pa === 'i2i') { setRef('outputs/' + name); $('useImg2Img').checked = true; syncUi(); saveInputs(); toast('img2img 참고 이미지로 설정했습니다.', 'ok'); }
  if (b.dataset.pa === 'reveal') reveal(name);
});
async function reveal(name) { try { await api('/api/reveal', { name }); } catch (e) { toast(e.message, 'err'); } }

/* ---------- 갤러리 ---------- */
let galleryKey = '', galleryFilter = 'all', lastFiles = [];
function renderGallery(files, force) {
  lastFiles = files;
  const shown = files.filter(f => galleryFilter === 'all' || f.type === galleryFilter);
  const key = galleryFilter + '|' + shown.map(f => f.name + f.size_mb).join('|');
  if (key === galleryKey && !force) return;
  galleryKey = key;
  const g = $('gallery');
  if (!shown.length) { g.innerHTML = '<div class="empty" style="grid-column:1/-1">파일이 없습니다</div>'; return; }
  g.innerHTML = shown.map(f => `
    <div class="gitem" data-name="${esc(f.name)}" data-type="${f.type}" title="${esc(f.name)} (${f.size_mb}MB)">
      ${f.type === 'video'
        ? `<span class="tag">▶ 영상</span><video src="${fileUrl(f.name)}#t=0.1" muted preload="metadata"></video>`
        : `<img src="${fileUrl(f.name)}" loading="lazy" alt="" />`}
      <div class="nm">${esc(f.name)}</div>
    </div>`).join('');
  const cur = $('pactions').dataset.name;
  g.querySelectorAll('.gitem').forEach(el => el.classList.toggle('sel', el.dataset.name === cur));
}
$('gallery').addEventListener('click', (e) => {
  const it = e.target.closest('.gitem'); if (!it) return;
  showMedia(it.dataset.name, it.dataset.type, true);
});
document.querySelectorAll('#gFilter [data-f]').forEach(b => b.onclick = () => {
  galleryFilter = b.dataset.f;
  document.querySelectorAll('#gFilter [data-f]').forEach(x => x.classList.toggle('on', x === b));
  renderGallery(lastFiles, true);
});

/* ---------- 상태 폴링 ---------- */
let lastStatus = { running: false }, pollTimer = null, wasRunning = false;
function setStatusText(t, cls) { const el = $('statusTxt'); el.textContent = t; el.className = 'txt ' + (cls || ''); }
function fmtSec(s) { s = Math.max(0, Math.floor(s)); const m = Math.floor(s / 60); return m ? `${m}분 ${s % 60}초` : `${s}초`; }
async function refreshStatus() {
  clearTimeout(pollTimer);
  let d;
  try { d = await api('/api/status'); }
  catch (_) { setStatusText('스튜디오 서버에 연결할 수 없습니다', 'err'); pollTimer = setTimeout(refreshStatus, 4000); return; }
  lastStatus = d;
  const pct = Number(d.progress || 0);
  const cls = d.error ? 'err' : (d.step === '완료' ? 'done' : '');
  setStatusText(`${d.step}${d.running || pct ? ` · ${pct}%` : ''}${d.error ? ' — ' + d.error : ''}`, cls);
  $('progBar').style.width = pct + '%';
  $('bar').classList.toggle('busy', !!d.running);
  $('elapsed').textContent = d.started_at ? (d.running ? '경과 ' : '소요 ') + fmtSec((d.running ? d.now : (d.finished_at || d.now)) - d.started_at) : '';
  if (!d.running && !d.finished_at && d.started_at) $('elapsed').textContent = '';
  $('btnCancel').classList.toggle('hidden', !d.running);
  ['btnImg', 'btnVid', 'btnReel', 'btnScript'].forEach(id => $(id).disabled = !!d.running);
  document.querySelectorAll('.chip.sample').forEach(b => b.disabled = !!d.running);
  const lb = $('logBox');
  const atBottom = lb.scrollHeight - lb.scrollTop - lb.clientHeight < 30;
  if (lb.textContent !== (d.log || '')) { lb.textContent = d.log || ''; if (atBottom) lb.scrollTop = lb.scrollHeight; }
  if (!previewLocked) {
    if (d.last_video) showMedia(d.last_video, 'video');
    else if (d.last_image) showMedia(d.last_image, 'image');
  }
  if (d.running && d.last_image && $('refImage').value !== 'outputs/' + d.last_image) setRef('outputs/' + d.last_image);
  renderGallery(d.files || []);
  if (wasRunning && !d.running) {
    if (d.error) toast('오류: ' + d.error, 'err');
    else if (d.step === '취소됨') toast('작업을 중지했습니다.');
    else { toast('생성이 끝났습니다!', 'ok'); if (d.last_image && !d.last_video) setRef('outputs/' + d.last_image); }
  }
  wasRunning = !!d.running;
  pollTimer = setTimeout(refreshStatus, d.running ? 1500 : 8000);
}
async function refreshHealth() {
  try {
    const h = await api('/api/health');
    const q = $('bQwen');
    q.textContent = h.qwen_server ? 'Qwen4 서버 켜짐' : 'Qwen4 서버 꺼짐 · 단발 실행';
    q.className = 'badge ' + (h.qwen_server ? 'on' : 'off');
    const v = $('bVideo');
    v.textContent = h.video_model ? '동영상 모델 준비됨' : '동영상 모델 없음 (첫 실행 시 다운로드)';
    v.className = 'badge ' + (h.video_model ? 'on' : 'off');
  } catch (_) {}
}

/* ---------- 시작 ---------- */
loadInputs();
renderScenes();
showTab(currentTab);
syncUi();
refreshStatus();
refreshHealth();
setInterval(refreshHealth, 15000);
window.addEventListener('focus', () => { refreshStatus(); refreshHealth(); });
</script>
</body>
</html>
"""


def worker_job(payload: dict[str, object]) -> None:
    try:
        kind = str(payload.get("kind", "image"))
        idea = str(payload.get("idea", "")).strip()
        style = str(payload.get("style", "realistic"))
        img_prompt = str(payload.get("imgPrompt", "")).strip()
        vid_prompt = str(payload.get("vidPrompt", "")).strip()
        ref_image = str(payload.get("refImage", "")).strip()
        lora = str(payload.get("lora", "")).strip()
        lora_scale = str(payload.get("loraScale", "0.8")).strip()

        with STATE_LOCK:
            JOB_STATE.update({"running": True, "error": "", "log": "", "last_image": "", "last_video": "",
                              "progress": 5, "started_at": time.time(), "finished_at": 0.0, "kind": kind, "step": "준비 중..."})

        if kind == "script":
            scenes = []
            raw_json = str(payload.get("scriptScenesJson", "")).strip()
            if raw_json:
                try:
                    scenes = json.loads(raw_json)
                except json.JSONDecodeError:
                    scenes = []
                if not isinstance(scenes, list):
                    scenes = []
                scenes = [sc for sc in scenes if isinstance(sc, dict)
                          and str(sc.get("image_prompt", "")).strip() and str(sc.get("video_prompt", "")).strip()]
            if not scenes:
                script_txt = str(payload.get("scriptText", "")).strip()
                if not script_txt:
                    raise RuntimeError("대본을 입력해 주세요.")
                with STATE_LOCK:
                    JOB_STATE["step"] = "Qwen4로 대본 씬 분해 중..."
                scenes = generate_script_scenes_with_qwen(script_txt, style)
            vid_path = run_script_video(
                scenes,
                mode=str(payload.get("scriptMode", "multi")),
                img_w=int(payload.get("imgW", 768)),
                img_h=int(payload.get("imgH", 1024)),
                img_steps=int(payload.get("imgSteps", 9)),
                vid_w=int(payload.get("vidW", 512)),
                vid_h=int(payload.get("vidH", 768)),
                frames=int(payload.get("vidFrames", 97)),
                lora=lora,
                lora_scale=lora_scale,
            )
            with STATE_LOCK:
                JOB_STATE["last_video"] = vid_path.name
                JOB_STATE["step"] = "완료"
                JOB_STATE["progress"] = 100
            return

        if (kind in {"image", "reel"} and not img_prompt) or (kind in {"video", "reel"} and not vid_prompt):
            if not idea:
                raise RuntimeError("스토리 아이디어 또는 프롬프트를 입력해 주세요.")
            with STATE_LOCK:
                JOB_STATE["step"] = "Qwen4로 실사 프롬프트 생성 중..."
            prompts = generate_prompts_with_qwen(idea, style)
            if not img_prompt:
                img_prompt = prompts["image_prompt"]
            if not vid_prompt:
                vid_prompt = prompts["video_prompt"]
            append_log(f"[Image Prompt]\n{img_prompt}\n[Video Prompt]\n{vid_prompt}\n\n")

        if kind in {"image", "reel"}:
            with STATE_LOCK:
                JOB_STATE["step"] = "실사 이미지 생성 중 (mflux)..."
                JOB_STATE["progress"] = 20
            img_path = run_image_gen(
                img_prompt,
                width=int(payload.get("imgW", 768)),
                height=int(payload.get("imgH", 1024)),
                steps=int(payload.get("imgSteps", 9)),
                lora=lora,
                lora_scale=lora_scale,
                ref_image=ref_image if payload.get("useImg2Img") else "",
                img_strength=str(payload.get("imgStrength", "0.60")),
                prog_base=20,
                prog_span=35 if kind == "reel" else 75,
            )
            ref_image = str(img_path.relative_to(ROOT))
            with STATE_LOCK:
                JOB_STATE["last_image"] = img_path.name
                JOB_STATE["progress"] = 55 if kind == "reel" else 95

        if kind in {"video", "reel"}:
            with STATE_LOCK:
                JOB_STATE["step"] = "동영상 생성 중 (LTX-2.3 MLX)..."
            vid_path = run_video_gen(
                vid_prompt,
                image_path=ref_image,
                width=int(payload.get("vidW", 512)),
                height=int(payload.get("vidH", 768)),
                frames=int(payload.get("vidFrames", 97)),
                lora=lora if kind == "video" else "",
                lora_scale=lora_scale,
            )
            with STATE_LOCK:
                JOB_STATE["last_video"] = vid_path.name
                JOB_STATE["step"] = "완료"
                JOB_STATE["progress"] = 100
            return

        with STATE_LOCK:
            JOB_STATE["step"] = "완료"
            JOB_STATE["progress"] = 100
    except JobCancelled as exc:
        with STATE_LOCK:
            JOB_STATE["step"] = "취소됨"
        append_log(f"\n[취소] {exc}\n")
    except Exception as exc:
        with STATE_LOCK:
            JOB_STATE["error"] = str(exc)
            JOB_STATE["step"] = "오류 발생"
        append_log(f"\n[ERROR] {exc}\n")
    finally:
        with STATE_LOCK:
            JOB_STATE["running"] = False
            JOB_STATE["finished_at"] = time.time()
        CANCEL_EVENT.clear()


class StudioHandler(BaseHTTPRequestHandler):
    def _send_json(self, code: int, obj: object) -> None:
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _send_file(self, target: Path) -> None:
        """Range 요청 지원 (Safari 동영상 재생/탐색에 필요)."""
        ctype, _ = mimetypes.guess_type(str(target))
        size = target.stat().st_size
        start, end = 0, size - 1
        rng = self.headers.get("Range", "")
        m = re.match(r"bytes=(\d*)-(\d*)$", rng.strip())
        partial = bool(m and (m.group(1) or m.group(2)))
        if partial:
            if m.group(1):
                start = int(m.group(1))
                if m.group(2):
                    end = min(int(m.group(2)), size - 1)
            else:
                start = max(0, size - int(m.group(2)))
            if start >= size or start > end:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.end_headers()
                return
        length = end - start + 1
        self.send_response(206 if partial else 200)
        self.send_header("Content-Type", ctype or "application/octet-stream")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        if partial:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        try:
            with target.open("rb") as f:
                f.seek(start)
                remaining = length
                while remaining > 0:
                    chunk = f.read(min(1 << 20, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, fmt: str, *args: object) -> None:  # 상태 폴링 로그 소음 제거
        if "/api/status" in str(args[0] if args else ""):
            return
        super().log_message(fmt, *args)

    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/":
            body = HTML_PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if parsed.path == "/api/status":
            with STATE_LOCK:
                snap = dict(JOB_STATE)
            snap["files"] = list_outputs()
            snap["now"] = time.time()
            self._send_json(200, snap)
            return
        if parsed.path == "/api/health":
            self._send_json(200, {"qwen_server": qwen_server_up(),
                                  "vision": find_mmproj() is not None,
                                  "video_model": (ROOT / "models/ltx-2.3-mlx-q4").exists()})
            return
        if parsed.path.startswith("/outputs/"):
            rel = urllib.parse.unquote(parsed.path[len("/outputs/"):])
            target = (OUTPUTS_DIR / rel).resolve()
            if target.parent == OUTPUTS_DIR.resolve() and target.is_file():
                self._send_file(target)
                return
        self.send_error(404)

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length) if length > 0 else b"{}"
        try:
            payload = json.loads(body.decode("utf-8"))
        except json.JSONDecodeError:
            self._send_json(400, {"error": "잘못된 JSON"})
            return

        if self.path == "/api/upload":
            data_url = str(payload.get("dataUrl", ""))
            if "," not in data_url:
                self._send_json(400, {"error": "이미지 데이터가 올바르지 않습니다."})
                return
            header, b64data = data_url.split(",", 1)
            ext = ".png"
            if "jpeg" in header or "jpg" in header:
                ext = ".jpg"
            elif "webp" in header:
                ext = ".webp"
            OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
            fname = f"ref_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}{ext}"
            out_file = OUTPUTS_DIR / fname
            out_file.write_bytes(base64.b64decode(b64data))
            self._send_json(200, {"name": fname, "path": f"outputs/{fname}"})
            return

        if self.path == "/api/analyze":
            try:
                prompts = analyze_image_with_qwen(
                    str(payload.get("refImage", "")),
                    str(payload.get("note", "")),
                )
                self._send_json(200, prompts)
            except Exception as exc:
                self._send_json(400, {"error": str(exc)})
            return

        if self.path == "/api/script_parse":
            scenes = generate_script_scenes_with_qwen(
                str(payload.get("script", "")),
                str(payload.get("style", "ironic")),
            )
            self._send_json(200, {"scenes": scenes})
            return

        if self.path == "/api/random_idea":
            idea_txt = generate_random_idea_with_qwen(int(payload.get("theme", 1)))
            self._send_json(200, {"idea": idea_txt})
            return

        if self.path == "/api/expand":
            prompts = generate_prompts_with_qwen(
                str(payload.get("idea", "")),
                str(payload.get("style", "realistic")),
            )
            self._send_json(200, prompts)
            return

        if self.path == "/api/cancel":
            self._send_json(200, {"ok": cancel_current_job()})
            return

        if self.path == "/api/reveal":
            name = Path(str(payload.get("name", ""))).name
            target = (OUTPUTS_DIR / name) if name else OUTPUTS_DIR
            if not target.exists():
                self._send_json(404, {"error": "파일이 없습니다."})
                return
            args = ["open", "-R", str(target)] if target.is_file() else ["open", str(target)]
            subprocess.Popen(args)
            self._send_json(200, {"ok": True})
            return

        if self.path == "/api/run":
            with STATE_LOCK:
                if JOB_STATE["running"]:
                    self._send_json(409, {"error": "이미 생성 작업이 실행 중입니다."})
                    return
                JOB_STATE["running"] = True
            t = threading.Thread(target=worker_job, args=(payload,), daemon=True)
            t.start()
            self._send_json(200, {"ok": True})
            return

        self.send_error(404)


def main() -> None:
    p = argparse.ArgumentParser(description="Local Story → Image → Video Studio & CLI")
    p.add_argument("--serve", action="store_true", help="로컬 웹 스튜디오 실행")
    p.add_argument("--port", type=int, default=8090)
    p.add_argument("--idea", help="한국어 또는 영문 스토리 아이디어")
    p.add_argument("--style", default="ironic", choices=["ironic", "reels", "realistic", "cinematic"])
    p.add_argument("--image-prompt", default="")
    p.add_argument("--video-prompt", default="")
    p.add_argument("--prompt-only", action="store_true")
    p.add_argument("--image-only", action="store_true")
    p.add_argument("--run-all", action="store_true")
    p.add_argument("--script", default="", help="대본 텍스트 (멀티 씬 동영상 생성)")
    p.add_argument("--script-file", default="", help="대본 파일 경로")
    p.add_argument("--script-mode", default="multi", choices=["multi", "relay"])
    p.add_argument("--lora", default="")
    p.add_argument("--lora-scale", default="0.75")
    args = p.parse_args()

    if args.serve:
        print(f"로컬 미디어 스튜디오 실행 중: http://127.0.0.1:{args.port}")
        server = ThreadingHTTPServer(("127.0.0.1", args.port), StudioHandler)
        server.serve_forever()
        return

    script_txt = args.script
    if args.script_file:
        script_txt = Path(args.script_file).read_text(encoding="utf-8")

    if script_txt:
        scenes = generate_script_scenes_with_qwen(script_txt, args.style)
        print(json.dumps(scenes, ensure_ascii=False, indent=2))
        if args.prompt_only:
            return
        out = run_script_video(
            scenes, mode=args.script_mode, lora=args.lora, lora_scale=args.lora_scale
        )
        print("대본 동영상 생성 완료:", out)
        return

    if not args.idea and not args.image_prompt:
        p.error("--serve 또는 --idea / --script / --image-prompt 중 하나를 지정하세요.")

    img_p, vid_p = args.image_prompt, args.video_prompt
    if args.idea and (not img_p or not vid_p):
        prompts = generate_prompts_with_qwen(args.idea, args.style)
        img_p = img_p or prompts["image_prompt"]
        vid_p = vid_p or prompts["video_prompt"]
        print("[Image Prompt]", img_p)
        print("[Video Prompt]", vid_p)

    if args.prompt_only:
        return

    if args.image_only:
        out = run_image_gen(img_p, lora=args.lora, lora_scale=args.lora_scale)
        print("이미지 생성 완료:", out)
        return

    if args.run_all:
        img_out = run_image_gen(img_p, lora=args.lora, lora_scale=args.lora_scale)
        print("이미지 생성 완료:", img_out)
        vid_out = run_video_gen(vid_p, image_path=str(img_out.relative_to(ROOT)))
        print("동영상 생성 완료:", vid_out)


if __name__ == "__main__":
    main()
