"""Checks the plugin's AMD port (plan_vram_amd and friends) against Cary Palmer's Kintsugi-27B amd-v1.0 launcher.

AMD support is EXPERIMENTAL: nobody has run it on a real AMD card yet. What this test can check without one:
  1. Two numbers from real AMD PCs that Cary published: the 53,248-token window of an RX 9070 XT with 13,830 MiB free
     (professorpalmer/Kintsugi-27B#40) and the 122,880-token window of an RX 7800 XT next to an iGPU (#23).
  2. Every fake PC of tests/amd_scenarios.json against a hand transcription of start-server.ps1 (EXPECT below, worked
     out line by line from the launcher, separately from the plugin code): window, K/V type, card, HIP_VISIBLE_DEVICES,
     speed switches, and every server argument in order.
  3. tests/results/amd-dryrun-v1.0.json (made by tests/amd_dryrun.ps1 from the launcher's own -DryRun, recorded 3 Dec 2026): the
     same against what the launcher itself printed.
No GPU or model files needed:  python tests/test_plan_vram_amd.py
"""
import importlib.util, json, os, re, shutil, sys, tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
for k in list(os.environ):            # this PC's own engine / GPU variables must not leak into the plan
    if k.startswith(("KINTSUGI_", "ESCHA_", "GGML_", "LLAMA_")) or k in (
            "HIP_VISIBLE_DEVICES", "CUDA_VISIBLE_DEVICES", "ROCR_VISIBLE_DEVICES", "GPU_DEVICE_ORDINAL"):
        del os.environ[k]
ROOT = Path(tempfile.mkdtemp(prefix="hl27b-amd-"))
os.environ["HERMES_LOCAL_27B_ROOT"] = str(ROOT)
spec = importlib.util.spec_from_file_location("local27b", REPO / "plugin" / "local-27b" / "__init__.py")
p = importlib.util.module_from_spec(spec); spec.loader.exec_module(p)

SIZES = {"Kintsugi-27B-12G.gguf": 10546687168, "mmproj-Qwen3.8-27B-Q8_0.gguf": 629247008}
RealPath = p.Path


class FakePath(type(RealPath())):
    def exists(self):
        return self.name in SIZES or super().exists()

    def stat(self, *a, **k):
        if self.name in SIZES:
            return os.stat_result((0, 0, 0, 0, 0, 0, SIZES[self.name], 0, 0, 0))
        return super().stat(*a, **k)


p.Path = FakePath
BUNDLE = ROOT / "kintsugi" / "amd" / "Kintsugi-27B"
BUNDLE.mkdir(parents=True)
BUILD = {  # BUILD.txt of the two amd-v1.0 zips
    "rdna3": {"targets": "gfx1100;gfx1101", "family": "rdna3", "bundle_rdna3": "Kintsugi-27B-amd-v1.0-rdna3-win-x64.zip",
              "bundle_rdna4": "Kintsugi-27B-amd-v1.0-rdna4-win-x64.zip"},
    "rdna4": {"targets": "gfx1200;gfx1201", "family": "rdna4", "bundle_rdna3": "Kintsugi-27B-amd-v1.0-rdna3-win-x64.zip",
              "bundle_rdna4": "Kintsugi-27B-amd-v1.0-rdna4-win-x64.zip"},
}
BAKED = {"rdna3": {"GGML_ESCHA_PREFILL": "i8", "GGML_ESCHA_HIP_I8": "1", "GGML_ESCHA_HIP_READ": "fused", "GGML_HIP_GDN_MMA": "1"},
         "rdna4": {"GGML_ESCHA_PREFILL": "i8", "GGML_ESCHA_HIP_I8": "1", "GGML_ESCHA_HIP_READ": "fused", "GGML_ESCHA_HIP_FUSE": "1"}}
# name -> (device, HIP_VISIBLE_DEVICES, free MiB, kv, window, fixed, margin, micro-batch, draft, tune env), worked out
# by hand from start-server.ps1 lines 152-261 (card, free), 264-378 (window), 385-405 (drafting, switches).
EXPECT = {
    "rx9070xt-desktop":               ("ROCm0", None, 15700, "q4_0", 73728, 12922, 1024, 1024, 3, BAKED["rdna4"]),
    "rx9070xt-issue40-vision-off":    ("ROCm0", None, 13830, "q4_0", 53248, 11558, 1024, 1024, 3, BAKED["rdna4"]),
    "rx7800xt-issue23-vision-off":    ("ROCm0", "1", 15450, "q4_0", 122880, 11558, 1024, 1024, 3, BAKED["rdna3"]),
    "rx9070xt-busy-vision-gpu":       None,     # 0 tokens fit: the launcher stops
    "rx9070xt-busy-vision-cpu":       ("ROCm0", None, 13830, "q4_0", 53248, 11558, 1024, 1024, 3, BAKED["rdna4"]),
    "rx9060xt-windows-sees-more-use": ("ROCm0", None, 15068, "q4_0", 49152, 12922, 1024, 1024, 3, BAKED["rdna4"]),
    "rx7900xtx-headless":             ("ROCm0", None, 24260, "q8_0", 262144, 12922, 512, 1024, 3, BAKED["rdna3"]),
    "rx7800xt-next-to-igpu":          ("ROCm0", "1", 15450, "q4_0", 65536, 12922, 1024, 1024, 3, BAKED["rdna3"]),
    "rx7900xt-and-rx7900xtx":         ("ROCm0", "1", 23860, "q8_0", 249856, 12922, 1024, 1024, 3, BAKED["rdna3"]),
    "rx7900xt-autotune":              ("ROCm0", None, 19964, "q8_0", 155648, 12922, 1024, 512, 4,
                                       {"GGML_ESCHA_HIP_GEMV": "tiles", "GGML_HIP_GDN_MMA": "1"}),
    "rx7900xtx-draft-off":            ("ROCm0", None, 24260, "q8_0", 262144, 12922, 1024, 1024, 0, {}),
    "rdna4-card-rdna3-bundle":        None,
    "rx7600-not-supported":           None,
}

fails = 0


def check(ok, msg):
    global fails
    fails += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {msg}")


def launch(vision):
    j = json.loads((REPO / "config" / "kintsugi-amd-launch.json").read_text(encoding="utf-8"))
    j["vram_plan"] = {"engine": "kintsugi-amd", "vision": vision}
    return p._variant(p._expand(j), uncensored=False)


def cary_args(dev, ctx, kv, ub, draft, vision):
    """start-server.ps1 lines 385-392 and 440-453 (KINTSUGI_LAYER=0, no key file), without --host / --port."""
    a = ["-m", "Kintsugi-27B-12G.gguf", "--device", dev, "-ngl", "99", "-c", str(ctx), "-fa", "on", "-np", "1",
         "-ub", str(ub), "--fit", "off", "--jinja", "-ctk", kv, "-ctv", kv, "--kq-mask-packed", "--cache-ram", "4096",
         "--backend-sampling", "--reasoning-budget", "20480", "-n", "24576", "--reasoning-budget-message",
         "Now produce the complete answer.", "--reasoning-effort-allow", "medium", "--reasoning-effort-fallback", "medium",
         "--reasoning-max-tokens-floor", "24576"]
    if draft > 0:
        a += ["--spec-type", "ngram-mod,draft-mtp", "--spec-draft-n-max", str(draft), "--spec-draft-n-max-tail",
              str(max(4, draft)), "-ctkd", "q8_0", "-ctvd", "q8_0", "--spec-lookup-n-max", "32", "--spec-draft-window", "16384"]
    a += ["--chat-template-file", "kintsugi.jinja"]
    if vision != "off":
        a += ["--mmproj", "mmproj-Qwen3.8-27B-Q8_0.gguf", "--image-max-tokens", "2048"]
        if vision == "cpu":
            a += ["--no-mmproj-offload"]
    return a


def short(args):          # paths -> file names, so the plugin's install paths compare with the launcher's
    return [Path(x).name if ("\\" in x or "/" in x) else x for x in args]


def run(sc):
    """The plugin's decision for one fake PC: (settings after the plan, gpu view) or the RuntimeError text."""
    tune = BUNDLE / "autotune.txt"
    tune.unlink(missing_ok=True)
    if sc.get("autotune"):
        tune.write_text("\n".join(sc["autotune"]) + "\n", encoding="utf-8")
    try:
        card = p.amd_pick_card("\n".join(sc["devices"]), BUILD[sc["bundle"]])
        name = card["name"]
        gpu = p.amd_gpu_view(card, sc["used_mib"], [{"name": name, "res": 2560 if sc["display"] else 0}])
        return p._apply_vram_plan(launch(sc["vision"]), gpu), gpu
    except RuntimeError as e:
        return str(e), None
    finally:
        tune.unlink(missing_ok=True)


scen = json.loads((REPO / "tests" / "amd_scenarios.json").read_text(encoding="utf-8"))["scenarios"]
check(set(EXPECT) == {s["name"] for s in scen}, "every scenario has a hand-worked expectation")
results = {}
for sc in scen:
    s, gpu = run(sc)
    results[sc["name"]] = (s, gpu)
    want = EXPECT.get(sc["name"])
    if want is None:
        check(isinstance(s, str) and sc.get("expect_error", "") in s, f"{sc['name']}: refused ({str(s)[:90]})")
        continue
    if isinstance(s, str):
        check(False, f"{sc['name']}: refused: {s}"); continue
    dev, hip, free, kv, ctx, fixed, margin, ub, draft, tune = want
    plan = s["_plan"]
    check((plan["ctx"], plan["kv"], plan["fixed"], plan["margin"], gpu["free"]) == (ctx, kv, fixed, margin, free),
          f"{sc['name']}: window {plan['ctx']} {plan['kv']}, fixed {plan['fixed']}, margin {plan['margin']}, free {gpu['free']}")
    if sc.get("expect_window"):
        check(plan["ctx"] == sc["expect_window"], f"{sc['name']}: {sc['expect_window']} tokens as in {sc['source'].split(':')[0]}")
    check(short(s["args"]) == cary_args(dev, ctx, kv, ub, draft, sc["vision"]), f"{sc['name']}: server arguments, in order")
    env = s["env"]
    check(env.get("HIP_VISIBLE_DEVICES") == hip, f"{sc['name']}: HIP_VISIBLE_DEVICES {env.get('HIP_VISIBLE_DEVICES')}")
    got_tune = {k: env[k] for k in env if k in p._AMD_TUNE_KEYS}
    want_tune = {**tune}
    want_tune.setdefault("GGML_ESCHA_PREFILL", "recon")      # line 404: the exact read when nothing chose one
    check(got_tune == want_tune, f"{sc['name']}: speed switches {got_tune}")
    drafting = {k: env.get(k) for k in ("LLAMA_RS_REPLAY", "GGML_CUDA_SHARED_POOL", "LLAMA_MTP_DRAFT_UBATCH")}
    check(drafting == ({"LLAMA_RS_REPLAY": "1", "GGML_CUDA_SHARED_POOL": "1", "LLAMA_MTP_DRAFT_UBATCH": "256"} if draft
                       else dict.fromkeys(drafting)), f"{sc['name']}: drafting variables {'on' if draft else 'off'}")
    check(all(env.get(k) == v for k, v in {"GGML_CUDA_BATCH_INVARIANT": "1", "LLAMA_ARG_CHECKPOINT_EVERY_NT": "8192",
                                             "GGML_CUDA_POOL_RESERVE_MIB": "96"}.items())
          and not any(k.startswith("GGML_CUDA_DEDICATED") or k.startswith("LLAMA_HEAD2") for k in env),
          f"{sc['name']}: fixed variables; no CUDA-only ones (ceiling, two-stage head)")

# The plugin's own additions on top of Cary's rules (documented in docs/OTHER-GPUS.md):
busy = next(x for x in scen if x["name"] == "rx9070xt-busy-vision-gpu")
s, _ = run({**busy, "vision": "auto"})
check(not isinstance(s, str) and s["_plan"]["vision"] == "cpu" and s["_plan"]["ctx"] == 53248,
      "vision auto: moves the encoder to the CPU when the card has no room for it (instead of not starting)")
desk = next(x for x in scen if x["name"] == "rx9070xt-desktop")
card = p.amd_pick_card("\n".join(desk["devices"]), BUILD["rdna4"])
gpu = p.amd_gpu_view(card, 600, [{"name": card["name"], "res": 2560}])
s = launch("gpu"); s["vram_plan"]["ctx"] = 65536
check(p._apply_vram_plan(s, gpu)["_plan"]["ctx"] == 65536, "vram_plan ctx (the installer's window) caps a larger fit")
s = launch("gpu"); s["vram_plan"]["ctx"] = 131072
r = p._apply_vram_plan(s, gpu)
check(r["_plan"]["ctx"] == 73728 and "WARNING" in r["_plan_note"], "a smaller fit than the installer's window starts, with a warning")
check(p.amd_gpu_view(card, 0, None)["display"] is True, "display unknown (no adapter list): the desktop reserve stays on")
check(p.amd_gpu_view(card, 0, [{"name": "AMD Radeon RX 9070 XT", "res": 0}])["display"] is False, "no resolution: headless")
check(p.amd_pick_card("\n".join(desk["devices"]), BUILD["rdna4"], user_vis="HIP_VISIBLE_DEVICES=0")["hip_visible"] is None,
      "a GPU list of the user's own: nothing hidden")

# Uncensored entry on AMD: the vector and --cvec-mode project, nothing else changed (the engine source of amd-v1.0,
# 82eb8812b, has both: common/arg.cpp --cvec-mode add|project, src/llama-adapter.cpp projection with ggml ops).
raw = p._expand(json.loads((REPO / "config" / "kintsugi-amd-launch.json").read_text(encoding="utf-8")))
unc = p._variant(raw, True)["args"]
check(unc[unc.index("--cvec-mode") + 1] == "project" and "--control-vector" in unc, "uncensored: vector + --cvec-mode project")
check(p._variant(raw, False)["args"] == [a for i, a in enumerate(unc) if a not in p._VECTOR_FLAGS and
                                          (i == 0 or unc[i - 1] not in p._VECTOR_FLAGS)], "plain: the same without the vector")

# 3. Against the launcher's own dry run, when it has been recorded.
rec_file = REPO / "tests" / "results" / "amd-dryrun-v1.0.json"
if rec_file.exists():
    rec = json.loads(rec_file.read_text(encoding="utf-8"))
    for b in ("rdna3", "rdna4"):
        check(all(rec["bundles"][b].get(k) == v for k, v in BUILD[b].items()), f"recorded BUILD.txt of {b} as above")
    for sc in scen:
        r = rec["runs"].get(sc["name"])
        if not r:
            check(False, f"dry run of {sc['name']} not recorded: run tests/amd_dryrun.ps1"); continue
        out = "\n".join(r["out"])
        s, gpu = results[sc["name"]]
        if r["exit"] != 0:
            check(isinstance(s, str), f"dry run {sc['name']}: the launcher stops, and so does the plugin")
            continue
        if isinstance(s, str):
            check(False, f"dry run {sc['name']}: the launcher starts, the plugin refused: {s}"); continue
        m = re.search(r"^kv\s+(\S+), window (\d+) tokens.*?fixed (\d+) MiB, margin (\d+) MiB", out, re.M)
        plan = s["_plan"]
        check(m and (m.group(1), int(m.group(2)), int(m.group(3)), int(m.group(4))) == (plan["kv"], plan["ctx"], plan["fixed"], plan["margin"]),
              f"dry run {sc['name']}: kv line {m.group(0) if m else None}")
        hv = re.search(r"^env\s+HIP_VISIBLE_DEVICES=(\S+)", out, re.M)
        check((None if not hv or hv.group(1) == "(not" else hv.group(1)) == s["env"].get("HIP_VISIBLE_DEVICES"),
              f"dry run {sc['name']}: HIP_VISIBLE_DEVICES")
        tl = re.search(r"^tune\s+(.*?); micro-batch", out, re.M)
        # the switches after the explanation in brackets; KINTSUGI_UB / KINTSUGI_DRAFT are launcher settings that become
        # arguments (-ub, --spec-draft-n-max), checked with the arguments below
        tune_txt = re.sub(r"\([^)]*\)", "", tl.group(1)) if tl else ""
        rec_tune = {k: v for k, v in (kv.split("=", 1) for kv in re.findall(r"\b([A-Z][A-Z0-9_]+=\S+)", tune_txt))
                    if not k.startswith("KINTSUGI_")}
        rd = re.search(r"; read (\S+)$", re.search(r"^spec\s+(.*)$", out, re.M).group(1))
        rec_tune["GGML_ESCHA_PREFILL"] = rd.group(1)          # the prompt read the launcher ends up with
        got = {k: v for k, v in s["env"].items() if k in rec_tune}
        check(got == rec_tune, f"dry run {sc['name']}: speed switches {rec_tune}")
        al = re.search(r"^args\s+(.*)$", out, re.M)
        toks = [a or b for a, b in re.findall(r'"([^"]*)"|(\S+)', al.group(1))] if al else []
        drop = [i for i, t in enumerate(toks) if t in ("--host", "--port")]
        toks = [t for i, t in enumerate(toks) if i not in drop and i - 1 not in drop]
        check(short(toks) == short(s["args"]), f"dry run {sc['name']}: every server argument")
else:
    print("note tests/results/amd-dryrun-v1.0.json not recorded yet (tests/amd_dryrun.ps1): checked against the hand transcription only")

shutil.rmtree(ROOT, ignore_errors=True)
print("all passed" if not fails else f"{fails} failed")
sys.exit(1 if fails else 0)
