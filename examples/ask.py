"""서버(./scripts/server.sh)가 켜진 상태에서 Python으로 Qwen4 호출하는 예제.
사용: .venv/bin/python examples/ask.py "질문"
      .venv/bin/python examples/ask.py --file 긴문서.txt "이 문서 요약해줘"
"""
import argparse
from openai import OpenAI

p = argparse.ArgumentParser()
p.add_argument("prompt")
p.add_argument("--file", help="긴 문서를 컨텍스트로 넣기")
p.add_argument("--effort", default=None, help="xhigh|high|low|off")
a = p.parse_args()

client = OpenAI(base_url="http://127.0.0.1:8080/v1", api_key="local")
content = a.prompt
if a.file:
    content = open(a.file, encoding="utf-8").read() + "\n\n" + a.prompt

extra = {}
if a.effort:
    extra["chat_template_kwargs"] = {"reasoning_effort": a.effort}

stream = client.chat.completions.create(
    model="qwen4",
    messages=[{"role": "user", "content": content}],
    stream=True,
    extra_body=extra or None,
)
thinking = False
for chunk in stream:
    d = chunk.choices[0].delta
    r = getattr(d, "reasoning_content", None)
    if r:
        if not thinking:
            print("\033[2m[생각 중]\n", end=""); thinking = True
        print(r, end="", flush=True)
    if d.content:
        if thinking:
            print("\033[0m\n[답변]\n", end=""); thinking = False
        print(d.content, end="", flush=True)
print()
