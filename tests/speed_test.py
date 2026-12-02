"""Decode/prefill speed from llama-server's own timings. Same 3 prompts for every server; greedy; thinking off.
  python speed_test.py --url http://127.0.0.1:18094 --label kintsugi [--key-file path]"""
import argparse, json, urllib.request
from pathlib import Path

PROMPTS = [
    "Write a Python module with a class LRUCache (get, put, capacity) and unit tests using unittest. Code only.",
    "Explain, in about 300 words, how a hash table handles collisions, with a small example.",
    "Write a bash script that backs up a folder to a dated .tar.gz, keeps the last 7 backups, and logs what it did.",
]

ap = argparse.ArgumentParser(); ap.add_argument("--url", required=True); ap.add_argument("--label", required=True)
ap.add_argument("--key-file"); a = ap.parse_args()
key = Path(a.key_file).read_text().strip() if a.key_file else None
rows = []
for p in PROMPTS:
    body = {"model": "local", "messages": [{"role": "user", "content": p}], "max_tokens": 600, "temperature": 0,
            "chat_template_kwargs": {"enable_thinking": False}}
    h = {"Content-Type": "application/json", **({"Authorization": f"Bearer {key}"} if key else {})}
    with urllib.request.urlopen(urllib.request.Request(f"{a.url}/v1/chat/completions", json.dumps(body).encode(), h), timeout=600) as r:
        t = json.loads(r.read()).get("timings", {})
    rows.append((t.get("predicted_n"), t.get("predicted_per_second"), t.get("prompt_per_second")))
dec = sum(r[1] for r in rows) / len(rows)
print(f"{a.label}: decode {dec:.1f} tok/s (per prompt: {', '.join(f'{r[1]:.0f}' for r in rows)}; tokens {[r[0] for r in rows]})")
