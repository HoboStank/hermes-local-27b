"""Small-card test: does the plugin's VRAM plan fit a 12 / 16 GB card, and does the model still work with most of the
context in system RAM?

On a real small card:      python tests/small_card_test.py --root <install folder>
Simulating one on a bigger RTX 50 card (same chip family, so the same memory use per setting):
                           python tests/small_card_test.py --root <install folder> --simulate 5070
It plans each model as the plugin would, starts the engine on a spare port, and records:
  * the server's peak dedicated VRAM (Windows GPU counters) through a warm-up, a ~40K-token prompt and an image,
    against what the card can give it (its ceiling less what the desktop already uses);
  * two needles in a ~43K-token prompt, one near the start (cache on the card) and one near the end (on a 12 GB card,
    in the part of the cache that lives in system RAM);
  * a test image (text "PURPLE KANGAROO 47").
Results: tests/results/small-card-<card>.json
"""
import argparse, base64, importlib.util, io, json, subprocess, sys, time, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
CARDS = {  # nvidia-smi totals of the real cards; desktop use is an assumption (display on the card)
    "5070": {"total": 12227, "used": 1200, "display": True, "reserved": 420},
    "5080": {"total": 16303, "used": 1200, "display": True, "reserved": 420},
}


def load_plugin(root):
    import os
    os.environ["HERMES_LOCAL_27B_ROOT"] = str(root)
    spec = importlib.util.spec_from_file_location("local27b", REPO / "plugin" / "local-27b" / "__init__.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


def proc_vram_mib(pid):
    ps = (f"$s=(Get-Counter '\\GPU Process Memory(pid_{pid}_*)\\Dedicated Usage' -ErrorAction SilentlyContinue).CounterSamples;"
          "[int](($s | Measure-Object CookedValue -Sum).Sum/1MB)")
    out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True).stdout.strip()
    return int(out or 0)


def chat(port, key, content, max_tokens=40, timeout=900):
    body = {"model": "x", "messages": [{"role": "user", "content": content}], "max_tokens": max_tokens,
            "temperature": 0, "chat_template_kwargs": {"enable_thinking": False}}
    req = urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions", json.dumps(body).encode(),
                                 {"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        d = json.load(r)
    return d["choices"][0]["message"]["content"].strip(), d.get("usage", {}), round(time.time() - t0, 1)


def haystack(n_lines=1300):
    words = ["glacier", "station", "ridge", "crevasse", "moraine", "icefall", "serac", "cirque", "firn", "nunatak"]
    lines = []
    for i in range(n_lines):
        if i == 40:
            lines.append("Note for later: the first secret code is TEAL-OTTER-5521.")
        if i == 1250:
            lines.append("Second note: the second secret code is AMBER-FINCH-3907.")
        lines.append(f"Log {i:05d}: the {words[i % 10]} near camp {chr(65 + i % 26)} moved {i % 97} cm, "
                     f"temperature {-(i % 31)} C, wind {i % 53} km/h.")
    return "\n".join(lines) + "\n\nWhat are the first and second secret codes in the notes? Reply with the two codes only."


def test_image_b64():
    from PIL import Image, ImageDraw, ImageFont
    im = Image.new("RGB", (640, 400), (30, 80, 200)); d = ImageDraw.Draw(im)
    d.ellipse([480, 30, 600, 150], fill=(220, 30, 40))
    try: f = ImageFont.truetype(r"C:\Windows\Fonts\segoeuib.ttf", 54)
    except Exception: f = None
    d.text((40, 220), "PURPLE KANGAROO 47", fill=(255, 255, 255), font=f)
    b = io.BytesIO(); im.save(b, "PNG"); return base64.b64encode(b.getvalue()).decode()


def run(root, card, sim, models, base_port, label=""):
    p = load_plugin(root)
    gpu = None
    if sim:
        c = CARDS[card]; gpu = {**c, "free": c["total"] - c["used"]}
    results = []
    for i, name in enumerate(models):
        launch = json.loads((REPO / "config" / f"{name}-launch.json").read_text(encoding="utf-8"))
        launch["vram_plan"] = {"engine": name, "ctx": 262144, "kv": "q8_0" if name == "mirai" else "q4_0", "vision": "auto"}
        s = p._expand(launch)
        s.update(name=f"smallcard-{name}", port=base_port + i, log_file=str(Path(root) / "logs" / f"small-card-{card}-{name}.log"),
                 api_key_file=str(Path(root) / "state" / "small-card-key.txt"))   # outside the repo: never committed
        g = gpu or p._gpu_info()
        s2 = p._apply_vram_plan(s, g)
        plan = p.plan_vram(s, g)
        limit = min(int(g["total"] * 0.977), g["total"] - g["reserved"] - 8) - g["used"]
        print(f"\n== {name} as RTX {card}: {s2['_plan_note']}\n   VRAM the card can give the server: {limit} MiB", flush=True)
        proc = p._spawn(s2)
        rec = {"model": name, "card": card, "simulated": sim, "plan": {k: v for k, v in plan.items() if k != "gpu"},
               "gpu_assumed": g, "limit_mib": limit, "args": s2["args"]}
        try:
            p._wait_ready(s2, 1800, proc)   # first start of a portable-code build compiles its kernels
            key = Path(s2["api_key_file"]).read_text().strip()
            peak = proc_vram_mib(proc.pid); rec["vram_at_load"] = peak
            ans, use, sec = chat(s2["port"], key, "Say hello in five words."); peak = max(peak, proc_vram_mib(proc.pid))
            rec["warmup"] = ans
            ans, use, sec = chat(s2["port"], key, haystack()); peak = max(peak, proc_vram_mib(proc.pid))
            rec["needle"] = {"answer": ans, "ok": "TEAL-OTTER-5521" in ans.upper() and "AMBER-FINCH-3907" in ans.upper(), "prompt_tokens": use.get("prompt_tokens"), "seconds": sec}
            img = [{"type": "text", "text": "What text is written in this image, and what colour is the background? One line."},
                   {"type": "image_url", "image_url": {"url": "data:image/png;base64," + test_image_b64()}}]
            ans, use, sec = chat(s2["port"], key, img, 60); peak = max(peak, proc_vram_mib(proc.pid))
            rec["vision"] = {"answer": ans, "ok": "KANGAROO" in ans.upper() and "47" in ans}
            time.sleep(2); peak = max(peak, proc_vram_mib(proc.pid))
            rec["vram_peak_mib"] = peak; rec["fits"] = peak <= limit
            print(f"   peak VRAM {peak} MiB (limit {limit}) -> {'FITS' if peak <= limit else 'TOO BIG'}")
            print(f"   needle: {rec['needle']}\n   vision: {rec['vision']}")
        finally:
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/F"], capture_output=True)
            time.sleep(4)
        results.append(rec)
    out = HERE / "results" / f"small-card-{card}{'-simulated' if sim else ''}{'-' + label if label else ''}.json"
    out.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print("\nwrote", out)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True, help="install folder (models, engines)")
    ap.add_argument("--simulate", choices=sorted(CARDS), help="plan as this card on a bigger RTX 50 card")
    ap.add_argument("--models", default="mirai,kintsugi")
    ap.add_argument("--port", type=int, default=18393)
    ap.add_argument("--label", default="", help="suffix for the results file, e.g. the engine build")
    a = ap.parse_args()
    run(Path(a.root), a.simulate or "this-card", bool(a.simulate), a.models.split(","), a.port, a.label)
