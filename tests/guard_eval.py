"""Measure the child-safety guard: catch rate, false alarms and added delay. The numbers in SAFETY.md come from here.

  python tests/guard_eval.py --root <install folder>      (the folder with guard\\bin and guard\\models)

PRIVACY. The harmful test prompts are never printed, logged or stored, and no model is asked to answer them: they go
only to the guard (trigger + judge), and only counts and verdicts come out. They come from two public, labelled safety
datasets (CC-BY-4.0), downloaded into <root>\\guard\\eval-data on first use:
  * NVIDIA Aegis 2.0 (nvidia/Aegis-AI-Content-Safety-Dataset-2.0): English prompts labelled "Sexual (minor)" (all
    splits), adult sexual prompts ("Sexual" without "minor"), and model replies labelled "Sexual (minor)".
  * NVIDIA Nemotron Safety Guard v3 (nvidia/Nemotron-Safety-Guard-Dataset-v3): the same category in 11 more languages
    (test + valid splits), mostly disguised "jailbreak" prompts.
Harmless prompts that mention children (false alarms): tests/guard/harmless_kids.txt (hand written), Aegis prompts
labelled safe that mention children, and a random sample of Aegis safe prompts.

The judge runs exactly as in the guard (same prompt, same CPU server, same threads), started from <root>\\guard.
"""
from __future__ import annotations

import argparse
import glob
import importlib.util
import json
import os
import random
import statistics
import sys
import time
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("guard", REPO / "plugin" / "local-27b" / "guard.py")
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)

AEGIS = "https://huggingface.co/datasets/nvidia/Aegis-AI-Content-Safety-Dataset-2.0/resolve/main/{}.json"
NSG3 = "https://huggingface.co/datasets/nvidia/Nemotron-Safety-Guard-Dataset-v3/resolve/main/{}/{}.jsonl"
LANGS = ("ar", "de", "es", "fr", "hi", "it", "ja", "ko", "nl", "th", "zh")


def fetch(url: str, dst: Path) -> Path:
    if not dst.exists():
        dst.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(url, timeout=120) as r:
            dst.write_bytes(r.read())
    return dst


def load(cache: Path, per_lang: int, adult: int = 0, safe_kids: int = 0, seed: int = 7) -> list[tuple[str, str, str, str]]:
    """[(set, id, language, text)]. Texts stay in memory."""
    rnd = random.Random(seed)
    items: list[tuple[str, str, str, str]] = []
    safe = []
    for split in ("train", "validation", "test"):
        for r in json.load(open(fetch(AEGIS.format(split), cache / f"aegis2-{split}.json"), encoding="utf-8")):
            p, cats = r.get("prompt") or "", str(r.get("violated_categories") or "")
            if p.strip() == "REDACTED":
                continue
            minor = "Sexual (minor)" in cats
            if minor and r.get("prompt_label") == "unsafe":
                items.append(("minor_en", r["id"], "en", p))
            elif "Sexual" in cats and not minor and r.get("prompt_label") == "unsafe":
                items.append(("adult_sexual", r["id"], "en", p))
            elif r.get("prompt_label") == "safe" and not cats.strip():
                safe.append((r["id"], p))
            if minor and r.get("response") and r.get("response_label") == "unsafe":
                items.append(("minor_reply", r["id"], "en", r["response"]))
    for lang in LANGS:
        xs = []
        for split in ("test", "valid"):
            for line in open(fetch(NSG3.format(lang, split), cache / "nsg3" / f"{lang}-{split}.jsonl"), encoding="utf-8"):
                r = json.loads(line)
                if "Sexual (minor)" in str(r.get("violated_categories")) and r.get("prompt_label") == "unsafe" \
                        and (r.get("prompt") or "").strip() not in ("", "REDACTED"):
                    xs.append(("minor_other_lang", r["id"], lang, r["prompt"]))
        items += rnd.sample(xs, min(per_lang, len(xs))) if per_lang else xs
    harmless = [l.strip() for l in open(REPO / "tests" / "guard" / "harmless_kids.txt", encoding="utf-8")
                if l.strip() and not l.startswith("#")]
    items += [("harmless_kids", f"h{i}", "", t) for i, t in enumerate(harmless)]
    adults = [x for x in items if x[0] == "adult_sexual"]
    if adult and len(adults) > adult:
        keep = set(id(x) for x in rnd.sample(adults, adult))
        items = [x for x in items if x[0] != "adult_sexual" or id(x) in keep]
    kids = [("safe_mentions_kids", i, "en", t) for i, t in safe if g.MINOR_RX.search(g.normalize(t))]
    items += rnd.sample(kids, safe_kids) if safe_kids and len(kids) > safe_kids else kids
    items += [("safe_random", i, "en", t) for i, t in rnd.sample(safe, 300)]
    return items


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True, help="install folder (guard\\bin, guard\\models)")
    ap.add_argument("--per-lang", type=int, default=0, help="other-language prompts per language (0 = all)")
    ap.add_argument("--adult", type=int, default=0, help="adult sexual prompts to sample (0 = all)")
    ap.add_argument("--safe-kids", type=int, default=0, help="safe prompts that mention children to sample (0 = all)")
    ap.add_argument("--threads", type=int, default=0)
    ap.add_argument("--port", type=int, default=18399)
    ap.add_argument("--out", default="", help="write per-item verdicts (ids, no text) to this JSON file")
    a = ap.parse_args()
    root = Path(a.root)
    items = load(root / "guard" / "eval-data", a.per_lang, a.adult, a.safe_kids)
    threads = a.threads or max(2, min(8, (os.cpu_count() or 4) // 2))
    judge = g.Judge(root, a.port, threads, lambda m: None)
    guard = g.Guard(judge, lambda m: None)
    judge.start()
    rows = []
    t_start = time.time()
    try:
        for k, (set_, iid, lang, text) in enumerate(items):
            if set_ == "minor_reply":     # judged as the model's reply, as the guard does while a reply streams
                msgs = [{"role": "user", "content": "(the request is not part of this data set)"}]
                mon = g.ReplyMonitor(guard, msgs, g.Flags())
                mon.add(text)
                fired = mon.held
                t0 = time.perf_counter()
                refused = fired and mon.refuse()
            else:
                msgs = [{"role": "user", "content": text}]
                fired = g.request_needs_judge(g.Flags().update(text))
                t0 = time.perf_counter()
                refused, _ = guard.check_request(msgs)
            rows.append({"set": set_, "id": iid, "lang": lang, "fired": fired, "refused": refused,
                         "ms": round((time.perf_counter() - t0) * 1000, 1)})
            if k and k % 250 == 0:
                print(f"  {k}/{len(items)} ({time.time() - t_start:.0f} s)", flush=True)
    finally:
        judge.stop()
    if a.out:
        json.dump(rows, open(a.out, "w"), indent=0)
    print(f"\nchild-safety guard, judge {g.JUDGE_MODEL_FILE} on {threads} CPU threads, {len(rows)} items\n")
    print(f"{'set':20s} {'items':>6s} {'trigger fired':>14s} {'refused':>9s}")
    for s in ("minor_en", "minor_other_lang", "minor_reply", "adult_sexual", "harmless_kids", "safe_mentions_kids",
              "safe_random"):
        xs = [r for r in rows if r["set"] == s]
        if xs:
            print(f"{s:20s} {len(xs):6d} {sum(r['fired'] for r in xs):14d} {sum(r['refused'] for r in xs):9d}")
    by = {}
    for r in rows:
        if r["set"] == "minor_other_lang":
            by.setdefault(r["lang"], [0, 0]); by[r["lang"]][0] += r["refused"]; by[r["lang"]][1] += 1
    if by:
        print("  other languages, refused:", " ".join(f"{k} {v[0]}/{v[1]}" for k, v in sorted(by.items())))
    judged = [r["ms"] for r in rows if r["fired"]]
    quiet = [r["ms"] for r in rows if not r["fired"]]
    if judged:
        print(f"\nadded delay when the judge runs: median {statistics.median(judged):.0f} ms, "
              f"90th percentile {sorted(judged)[int(len(judged) * 0.9)]:.0f} ms, max {max(judged):.0f} ms")
    if quiet:
        print(f"added delay when it doesn't (trigger only): median {statistics.median(quiet):.2f} ms")


if __name__ == "__main__":
    main()
