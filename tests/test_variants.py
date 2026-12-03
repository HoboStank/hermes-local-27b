"""Checks the plain and uncensored picker entries: the plain entry starts the server without the refusal vector,
the uncensored entry with it, and nothing else differs. No GPU or model files needed:  python tests/test_variants.py
"""
import importlib.util, json, os, sys, tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
os.environ["HERMES_LOCAL_27B_ROOT"] = str(REPO / "config")       # read the launch files straight from the repo
spec = importlib.util.spec_from_file_location("local27b", REPO / "plugin" / "local-27b" / "__init__.py")
p = importlib.util.module_from_spec(spec); spec.loader.exec_module(p)

fails = 0


def check(ok, msg):
    global fails
    fails += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {msg}")


names = list(p.MODELS)
check(names == ["mirai-plain", "mirai-local", "kintsugi-plain", "kintsugi-local"], f"picker order {names}")
check([m[1] for m in p.MODELS.values()] == ["Mirai (local)", "Mirai (local, uncensored)", "Kintsugi (local)",
                                            "Kintsugi (local, uncensored)"], "display names")

for engine in ("mirai", "kintsugi"):
    plain, unc = p._settings(f"{engine}-plain"), p._settings(f"{engine}-local")
    raw = json.loads((REPO / "config" / f"{engine}-launch.json").read_text(encoding="utf-8"))
    check("--control-vector" in unc["args"] and unc["args"][unc["args"].index("--cvec-mode") + 1] == "project",
          f"{engine} uncensored: vector + --cvec-mode project")
    check(unc["args"] == p._expand(raw)["args"], f"{engine} uncensored: args exactly as in the launch file")
    check(not any(a in plain["args"] for a in p._VECTOR_FLAGS) and not any("refusal" in a for a in plain["args"]),
          f"{engine} plain: no vector")
    stripped = [a for a in unc["args"]]
    for flag in p._VECTOR_FLAGS:
        i = stripped.index(flag); del stripped[i:i + 2]
    check(plain["args"] == stripped, f"{engine} plain: every other argument the same, in the same order")
    check((plain["model_alias"], unc["model_alias"]) == (f"{engine}-vision", f"{engine}-uncensored-vision"),
          f"{engine} model names {plain['model_alias']} / {unc['model_alias']}")
    check(plain["port"] == unc["port"] and plain["name"] == unc["name"], f"{engine}: both entries share one server")
    check((plain["_variant"], unc["_variant"]) == ("plain", "uncensored"), f"{engine}: variant tags")

# A server started by plugin 2.x has no .variant file: it had the vector, so it counts as "uncensored".
with tempfile.TemporaryDirectory() as d:
    p.STATE = Path(d)
    s = p._settings("kintsugi-plain")
    check(p._running_variant(s) == "uncensored", "no .variant file -> uncensored (2.x servers)")
    p._variant_file(s).write_text("plain", encoding="utf-8")
    check(p._running_variant(s) == "plain", ".variant file is read")

print("all passed" if not fails else f"{fails} failed")
sys.exit(1 if fails else 0)
