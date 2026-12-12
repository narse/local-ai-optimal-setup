#!/usr/bin/env python3
"""프롬프트 직접 입력 이미지 생성 창 (로컬 전용 http://127.0.0.1:8091)

실행: .venv/bin/python scripts/prompt_ui.py
"""
import json
import os
import queue
import subprocess
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
os.chdir(ROOT)
PORT = int(os.environ.get("PORT", "8091"))
GEN = "image/.venv/bin/mflux-generate-z-image-turbo"
LORA = "models/loras/z_image_realism.safetensors"
PREFIX = "Realism, 35mm photograph, "
SUFFIX = (", realistic smooth skin with fine natural texture, "
          "natural body proportions, unretouched candid photo, natural film grain")

jobs = queue.Queue()
state = {"log": [], "images": [], "busy": False, "queued": 0}
lock = threading.Lock()


def log(msg):
    with lock:
        state["log"].append(time.strftime("%H:%M:%S ") + msg)
        state["log"] = state["log"][-200:]


def worker():
    while True:
        job = jobs.get()
        with lock:
            state["busy"] = True
            state["queued"] = jobs.qsize()
        stamp = time.strftime("%Y%m%d_%H%M%S")
        outdir = f"outputs/custom_{stamp}"
        os.makedirs(outdir, exist_ok=True)
        os.makedirs("outputs/prompts", exist_ok=True)
        prompt = job["prompt"]
        if job["realism"]:
            prompt = PREFIX + prompt + SUFFIX
        with open(f"outputs/prompts/custom_{stamp}.txt", "w") as f:
            f.write(f"LoRA={job['lora']} steps={job['steps']} size={job['width']}x{job['height']} seed={job['seed'] or 'random'}\n{prompt}\n")
        for i in range(1, job["count"] + 1):
            out = f"{outdir}/img_{i:02d}.png"
            log(f"[{i}/{job['count']}] 생성 중… {out}")
            args = [GEN, "--model", "mflux-community/z-image-turbo-mflux-q4",
                    "--base-model", "z-image-turbo", "--prompt", prompt,
                    "--width", str(job["width"]), "--height", str(job["height"]),
                    "--steps", str(job["steps"]), "--output", out]
            if job["lora"] > 0:
                args += ["--lora-paths", LORA, "--lora-scales", str(job["lora"])]
            if job["seed"]:
                args += ["--seed", str(int(job["seed"]) + i - 1)]
            t = time.time()
            r = subprocess.run(args, capture_output=True, text=True)
            if r.returncode == 0 and os.path.exists(out):
                log(f"완료 ({time.time() - t:.0f}초) {out}")
                with lock:
                    state["images"].insert(0, out)
                    state["images"] = state["images"][:60]
            else:
                log("실패: " + (r.stderr or r.stdout)[-400:])
                break
        with lock:
            state["busy"] = False
            state["queued"] = jobs.qsize()
        jobs.task_done()


PAGE = """<!doctype html><html lang="ko"><head><meta charset="utf-8">
<title>프롬프트 이미지 생성</title>
<style>
body{font-family:-apple-system,sans-serif;margin:0;background:#111;color:#eee}
.wrap{display:flex;gap:20px;padding:20px}
.left{width:420px;flex:none}
textarea{width:100%;height:200px;background:#222;color:#eee;border:1px solid #444;border-radius:8px;padding:10px;font-size:14px;box-sizing:border-box}
label{display:block;margin:10px 0 4px;font-size:13px;color:#aaa}
input,select{background:#222;color:#eee;border:1px solid #444;border-radius:6px;padding:6px;width:100%;box-sizing:border-box}
.row{display:flex;gap:10px}.row>div{flex:1}
button{margin-top:16px;width:100%;padding:14px;font-size:16px;background:#3b82f6;color:#fff;border:0;border-radius:8px;cursor:pointer}
button:disabled{background:#555}
#log{margin-top:16px;background:#000;font:12px monospace;padding:10px;height:220px;overflow:auto;border-radius:8px;white-space:pre-wrap}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:12px;flex:1}
.grid img{width:100%;border-radius:8px;cursor:pointer}
.hint{font-size:11px;color:#888;margin-top:3px}label b{color:#7aa7ff;font-weight:600}
.chk{display:flex;align-items:center;gap:8px;margin-top:10px;font-size:13px}.chk input{width:auto}
</style></head><body><div class="wrap"><div class="left">
<h2>프롬프트 이미지 생성</h2>
<label>프롬프트 (영어 권장)</label>
<textarea id="p" placeholder="stunningly beautiful young adult woman in her early 20s, ..."></textarea>
<div class="chk"><input type="checkbox" id="realism" checked><span>실사 보정 문구 자동 추가 (앞: Realism 35mm / 뒤: 피부 질감)</span></div>
<div class="row"><div><label>장수 <b>1 ~ 50</b></label><input id="count" type="number" value="1" min="1" max="50"></div>
<div><label>LoRA 강도 <b>0 ~ 2.0</b></label><input id="lora" type="number" value="1.0" step="0.1" min="0" max="2"><div class="hint">추천 0.8~1.2 · 0=끔 · 1.3↑ 피부가 인형처럼 됨</div></div></div>
<div class="row"><div><label>Steps <b>4 ~ 40</b></label><input id="steps" type="number" value="7" min="4" max="40"><div class="hint">추천 7~12 · 높을수록 느림(7≈30초/장)</div></div>
<div><label>Seed (비우면 랜덤)</label><input id="seed" type="number"></div></div>
<label>크기</label><select id="size">
<option value="640x864">640×864 세로 (빠름)</option><option value="768x1024">768×1024 세로</option><option value="1024x768">1024×768 가로</option>
<option value="1024x1024">1024×1024 정사각</option><option value="896x1152">896×1152 세로 크게</option></select>
<button id="go" onclick="go()">생성</button>
<div id="st" style="margin-top:8px;font-size:13px;color:#aaa"></div>
<div id="log"></div></div>
<div class="grid" id="grid"></div></div>
<script>
async function go(){
  const p=document.getElementById('p').value.trim(); if(!p){alert('프롬프트를 입력하세요');return;}
  const [w,h]=document.getElementById('size').value.split('x');
  const clamp=(id,lo,hi)=>{const e=document.getElementById(id);let v=+e.value;if(isNaN(v))v=lo;v=Math.min(hi,Math.max(lo,v));e.value=v;return v;};
  clamp('count',1,50);clamp('lora',0,2);clamp('steps',4,40);
  await fetch('/generate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({
    prompt:p,realism:document.getElementById('realism').checked,
    count:+document.getElementById('count').value,lora:+document.getElementById('lora').value,
    steps:+document.getElementById('steps').value,seed:document.getElementById('seed').value,width:+w,height:+h})});
  poll();
}
let shown='';
async function poll(){
  const s=await (await fetch('/status')).json();
  document.getElementById('st').textContent=s.busy?('생성 중… 대기 '+s.queued+'건'):'대기 중';
  const l=document.getElementById('log'); l.textContent=s.log.join('\\n'); l.scrollTop=l.scrollHeight;
  const key=s.images.join('|'); if(key!==shown){shown=key;
    document.getElementById('grid').innerHTML=s.images.map(i=>`<a href="/${i}" target="_blank"><img src="/${i}"></a>`).join('');}
}
setInterval(poll,2000); poll();
</script></body></html>"""


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = unquote(urlparse(self.path).path)
        if path == "/":
            return self.send(200, PAGE.encode(), "text/html; charset=utf-8")
        if path == "/status":
            with lock:
                return self.send(200, json.dumps(state).encode(), "application/json")
        f = os.path.realpath(os.path.join(ROOT, path.lstrip("/")))
        if f.startswith(os.path.join(ROOT, "outputs") + os.sep) and f.endswith(".png") and os.path.isfile(f):
            with open(f, "rb") as fh:
                return self.send(200, fh.read(), "image/png")
        self.send(404, b"not found", "text/plain")

    def do_POST(self):
        if self.path != "/generate":
            return self.send(404, b"", "text/plain")
        d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        job = {
            "prompt": d["prompt"].strip(), "realism": bool(d.get("realism", True)),
            "count": max(1, min(50, int(d.get("count", 1)))),
            "lora": max(0.0, min(2.0, float(d.get("lora", 1.0)))),
            "steps": max(4, min(40, int(d.get("steps", 7)))),
            "seed": str(d.get("seed") or "").strip(),
            "width": int(d.get("width", 640)), "height": int(d.get("height", 864)),
        }
        jobs.put(job)
        with lock:
            state["queued"] = jobs.qsize()
        log(f"요청 추가: {job['count']}장, LoRA {job['lora']}, steps {job['steps']}")
        self.send(200, b"{}", "application/json")


if __name__ == "__main__":
    threading.Thread(target=worker, daemon=True).start()
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
    url = f"http://127.0.0.1:{PORT}"
    print(f"생성 창: {url}  (이 터미널 창을 닫으면 종료)")
    if os.environ.get("NO_BROWSER") != "1":
        webbrowser.open(url)
    srv.serve_forever()
