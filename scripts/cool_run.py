#!/usr/bin/env python3
"""온도 제한 실행기 — 팬 없는 맥북에어용.

macmon으로 CPU/GPU 온도를 읽어, 상한(HIGH)을 넘으면 작업 프로세스 전체를 일시정지(SIGSTOP)하고
하한(LOW)까지 식으면 이어서 실행(SIGCONT)합니다. 작업은 끊기지 않고 느려지기만 합니다.

사용법:
  python3 scripts/cool_run.py [--high 80 --low 74] -- ./scripts/gen_video.sh "프롬프트"
  python3 scripts/cool_run.py --pid 12345          # 이미 돌고 있는 작업에 붙이기
환경변수 TEMP_HIGH / TEMP_LOW 로도 지정 가능.
"""
import argparse
import json
import os
import signal
import subprocess
import sys
import time

ap = argparse.ArgumentParser()
ap.add_argument("--high", type=float, default=float(os.environ.get("TEMP_HIGH", 80)))
ap.add_argument("--low", type=float, default=float(os.environ.get("TEMP_LOW", 74)))
ap.add_argument("--pid", type=int, help="이미 실행 중인 작업의 PID (하위 프로세스 포함 제어)")
ap.add_argument("--interval", type=int, default=1000, help="온도 측정 간격 ms")
ap.add_argument("cmd", nargs=argparse.REMAINDER)
a = ap.parse_args()
cmd = a.cmd[1:] if a.cmd[:1] == ["--"] else a.cmd
if not cmd and not a.pid:
    ap.error("실행할 명령 또는 --pid 가 필요합니다")


def tree(root):
    """root와 모든 하위 프로세스 PID"""
    out, todo = [], [root]
    while todo:
        p = todo.pop()
        out.append(p)
        r = subprocess.run(["pgrep", "-P", str(p)], capture_output=True, text=True)
        todo += [int(x) for x in r.stdout.split()]
    return out


def send(root, sig):
    for p in tree(root):
        try:
            os.kill(p, sig)
        except ProcessLookupError:
            pass


def alive(pid):
    if child is not None:
        return child.poll() is None
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False


child = None
if cmd:
    child = subprocess.Popen(cmd)
    root = child.pid
else:
    root = a.pid

paused = False
paused_total = 0.0
paused_at = 0.0
t0 = time.time()


def cleanup(*_):
    send(root, signal.SIGCONT)
    if child is not None and child.poll() is None:
        send(root, signal.SIGTERM)
    sys.exit(130)


signal.signal(signal.SIGINT, cleanup)
signal.signal(signal.SIGTERM, cleanup)

mon = subprocess.Popen(["macmon", "pipe", "-i", str(a.interval)],
                       stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
print(f"[온도관리] {a.high:.0f}°C 넘으면 일시정지, {a.low:.0f}°C 이하에서 재개 (PID {root})", flush=True)
try:
    for line in mon.stdout:
        if not alive(root):
            break
        try:
            t = json.loads(line)["temp"]
        except (ValueError, KeyError):
            continue
        temp = max(t.get("cpu_temp_avg", 0), t.get("gpu_temp_avg", 0))
        if not paused and temp >= a.high:
            send(root, signal.SIGSTOP)
            paused, paused_at = True, time.time()
            print(f"[온도관리] {temp:.0f}°C → 일시정지", flush=True)
        elif paused and temp <= a.low:
            send(root, signal.SIGCONT)
            paused = False
            paused_total += time.time() - paused_at
            print(f"[온도관리] {temp:.0f}°C → 재개 (누적 대기 {paused_total:.0f}초)", flush=True)
finally:
    send(root, signal.SIGCONT)
    mon.terminate()

rc = child.wait() if child is not None else 0
el = time.time() - t0
print(f"[온도관리] 종료: 총 {el:.0f}초 중 냉각 대기 {paused_total:.0f}초", flush=True)
sys.exit(rc)
