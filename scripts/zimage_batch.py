#!/usr/bin/env python3
"""Z-Image-Turbo 연속 생성기 — 모델을 한 번만 로드하고 여러 장을 그립니다.

image/.venv/bin/python scripts/zimage_batch.py --jobs jobs.jsonl [--steps 9 --lora 1.0 --width 768 --height 1024]
jobs.jsonl: 한 줄에 {"prompt": "...", "output": "outputs/.../img.png", "seed": 123(선택)}
"""
import argparse
import json
import random
import sys
import gc
import time

import mlx.core as mx

from mflux.cli.parser.parsers import CommandLineParser
from mflux.models.z_image.cli.z_image_turbo_generate import ZImageTurboCommand, build_parser

LORA = "models/loras/z_image_realism.safetensors"
MODEL = "mflux-community/z-image-turbo-mflux-q4"

ap = argparse.ArgumentParser()
ap.add_argument("--jobs", required=True)
ap.add_argument("--steps", type=int, default=7)
ap.add_argument("--lora", type=float, default=1.0)
ap.add_argument("--width", type=int, default=640)
ap.add_argument("--height", type=int, default=864)
a = ap.parse_args()

jobs = [json.loads(l) for l in open(a.jobs) if l.strip()]
if not jobs:
    sys.exit("작업이 없습니다")

cli = ["--model", MODEL, "--base-model", "z-image-turbo", "--prompt", "x",
       "--width", str(a.width), "--height", str(a.height), "--steps", str(a.steps), "--output", "x.png"]
if a.lora > 0:
    cli += ["--lora-paths", LORA, "--lora-scales", str(a.lora)]
sys.argv = [sys.argv[0]] + cli
args = build_parser().parse_args()

import subprocess, os
subprocess.run([os.path.join(os.path.dirname(os.path.abspath(__file__)), "free_llm.sh")])
t0 = time.time()
print(f"모델 로딩 중… (1회만)", flush=True)
model = ZImageTurboCommand.load(args)
mx.set_cache_limit(2 * 1024**3)  # 캐시 상한 2GB
print(f"모델 로딩 완료 {time.time() - t0:.0f}초", flush=True)

fails = 0
for i, j in enumerate(jobs, 1):
    seed = int(j.get("seed") or random.randint(0, 2**31 - 1))
    t = time.time()
    print(f"[{i}/{len(jobs)}] {j['output']}", flush=True)
    try:
        img = ZImageTurboCommand.generate(model, args, seed, j["prompt"])
        img.save(path=j["output"], export_json_metadata=False)
        del img
        print(f"  완료 {time.time() - t:.0f}초 (seed {seed})", flush=True)
    except KeyboardInterrupt:
        raise
    except Exception as e:  # 한 장 실패해도 계속
        fails += 1
        print(f"  실패: {e}", flush=True)
    finally:
        gc.collect()
        mx.clear_cache()  # 장마다 작업용 메모리 비우기 (누적되면 스왑으로 느려짐)
print(f"전체 {len(jobs)}장 {time.time() - t0:.0f}초 (실패 {fails})", flush=True)
sys.exit(1 if fails == len(jobs) else 0)
