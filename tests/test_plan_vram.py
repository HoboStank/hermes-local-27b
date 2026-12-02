"""Checks the plugin's VRAM plan against the numbers measured in tests/results/small-card-*-simulated.json.

No GPU or model files needed (file sizes are faked), so CI runs it:  python tests/test_plan_vram.py
"""
import importlib.util, json, os, sys, tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
os.environ["HERMES_LOCAL_27B_ROOT"] = tempfile.gettempdir()
spec = importlib.util.spec_from_file_location("local27b", REPO / "plugin" / "local-27b" / "__init__.py")
p = importlib.util.module_from_spec(spec); spec.loader.exec_module(p)

SIZES = {  # bytes of the real files, as downloaded by the installer
    "Qwen3.8-27B-S-mirai.gguf": 11173346688, "mmproj-Qwen3.8-27B-base-f16.gguf": 927607008,
    "Kintsugi-27B-12G.gguf": 10546687168, "mmproj-Qwen3.8-27B-Q8_0.gguf": 629247008,
}
RealPath = p.Path


class FakePath(type(RealPath())):
    """Path whose model files 'exist' with their real sizes."""
    def exists(self):
        return self.name in SIZES or super().exists()

    def stat(self, *a, **k):
        if self.name in SIZES:
            return os.stat_result((0, 0, 0, 0, 0, 0, SIZES[self.name], 0, 0, 0))
        return super().stat(*a, **k)


p.Path = FakePath
p._ram_free_mib = lambda: 65536

CARDS = {"5070": {"total": 12227, "used": 1200, "free": 11027, "display": True, "reserved": 420},
         "5080": {"total": 16303, "used": 1200, "free": 15103, "display": True, "reserved": 420}}
EXPECT = {  # card, model -> (cells in VRAM, fixed MiB, vision), from tests/results/small-card-*-simulated.json
    ("5070", "mirai"): (13056, 8772, "cpu"), ("5070", "kintsugi"): (37632, 8867, "cpu"),
    ("5080", "mirai"): (144128, 8772, "cpu"), ("5080", "kintsugi"): (202240, 9719, "gpu"),
}


def launch(name, ctx=262144):
    j = json.loads((REPO / "config" / f"{name}-launch.json").read_text(encoding="utf-8"))
    j["vram_plan"] = {"engine": name, "ctx": ctx, "kv": "q8_0" if name == "mirai" else "q4_0",
                      "vision": "cpu" if name == "mirai" else "auto"}
    return p._expand(j)


fails = 0
for (card, name), (cells, fixed, vision) in EXPECT.items():
    s = launch(name)
    plan = p.plan_vram(s, CARDS[card])
    got = (plan["cells"], plan["fixed"], plan["vision"])
    ok = got == (cells, fixed, vision) and plan["ok"]
    fails += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {name} as RTX {card}: cells/fixed/vision {got}, expected {(cells, fixed, vision)}")

    a = p._apply_vram_plan(s, CARDS[card])["args"]
    want_cells = str(cells) if (name == "kintsugi" or cells < 262144) else None
    checks = [a[a.index("-c") + 1] == "262144",
              a[a.index("-ctk") + 1] == plan["kv"],
              (a[a.index("--kv-vram-cells") + 1] if "--kv-vram-cells" in a else None) == want_cells,
              ("--no-mmproj-offload" in a) == (vision == "cpu")]
    if not all(checks):
        fails += 1
        print(f"FAIL {name} as RTX {card}: launch args {checks}")

# Without a vram_plan (32 GB cards) the launch settings must pass through untouched.
s = p._expand(json.loads((REPO / "config" / "mirai-launch.json").read_text(encoding="utf-8")))
if p._apply_vram_plan(s, CARDS["5070"]) is not s:
    fails += 1; print("FAIL launch file without vram_plan was changed")
else:
    print("ok   32 GB launch files (no vram_plan) are left as they are")

# A card with no room must give the friendly error, not start the server.
try:
    p._apply_vram_plan(launch("mirai"), {**CARDS["5070"], "used": 6000, "free": 6227})
    fails += 1; print("FAIL a full card did not raise")
except RuntimeError as e:
    print("ok   full card ->", str(e)[:70], "...")

print("all passed" if not fails else f"{fails} failed")
sys.exit(1 if fails else 0)
