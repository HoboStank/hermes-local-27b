"""Runs Cary Palmer's AMD Linux launcher (Kintsugi-27B amd-v1.0 start-server.sh) in --dry-run mode on the fake PCs of
tests/amd_scenarios_linux.json and writes what it decided to tests/results/amd-dryrun-linux-v1.0.json.
tests/test_plan_vram_amd_linux.py then checks that the plugin's port decides the same (window, K/V type, card,
HIP_VISIBLE_DEVICES, context checkpoints, speed switches and every server argument).

Runs on Linux (any x86_64 Linux, also a container: no AMD card, no /dev/kfd, no ROCm). The launcher's own test hooks
(KINTSUGI_TEST_DEVICES, _KFD, _PLATFORM, _GLIBC, _GLIBCXX, _USED_MIB, _DISPLAY, _MEMLOCK) replace the device list, the
kernel's GPU topology, the platform and library checks, sysfs and ulimit -l, so it runs no program from bin/ and
starts nothing. Model files are stand-ins of the right size. Needs bash, curl (the launcher checks it is there), awk.

  python3 tests/amd_dryrun_linux.py --rdna3 <unpacked rdna3 tarball>/Kintsugi-27B --rdna4 <unpacked rdna4>/Kintsugi-27B

Run it again after a new AMD release, then python tests/test_plan_vram_amd_linux.py.
"""
import argparse, datetime, hashlib, json, os, re, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ap = argparse.ArgumentParser()
ap.add_argument("--rdna3", required=True)
ap.add_argument("--rdna4", required=True)
ap.add_argument("--out", default=str(HERE / "results" / "amd-dryrun-linux-v1.0.json"))
o = ap.parse_args()
if sys.platform != "linux":
    sys.exit("this runs Cary's Linux launcher: run it on Linux (a container is fine)")
scen = json.loads((HERE / "amd_scenarios_linux.json").read_text(encoding="utf-8"))["scenarios"]
bundles = {"rdna3": Path(o.rdna3).resolve(), "rdna4": Path(o.rdna4).resolve()}
result = {"release": "amd-v1.0", "made": datetime.date.today().isoformat(), "system": "", "bundles": {}, "runs": {}}
try:
    result["system"] = re.sub(r'^PRETTY_NAME="?(.*?)"?$', r"\1", next(l for l in open("/etc/os-release") if l.startswith("PRETTY_NAME=")).strip())
except Exception:
    pass
for b, d in bundles.items():
    build = {}
    for line in (d / "BUILD.txt").read_text(encoding="utf-8").splitlines():
        m = re.match(r"^(\S+) (.*)$", line)
        if m:
            build[m.group(1)] = m.group(2)
    build["start_server_sha256"] = hashlib.sha256((d / "start-server.sh").read_bytes()).hexdigest()
    result["bundles"][b] = build

KEEP = ("KINTSUGI_", "ESCHA_", "GGML_", "LLAMA_", "HIP_VISIBLE_DEVICES", "CUDA_VISIBLE_DEVICES", "ROCR_VISIBLE_DEVICES",
        "GPU_DEVICE_ORDINAL")
with tempfile.TemporaryDirectory(prefix="amd-dryrun-linux-") as work:
    work = Path(work)
    model = work / "Kintsugi-27B-12G.gguf"
    model.write_bytes(b"")                              # the launcher only checks that it exists
    mmproj = work / "mmproj-Qwen3.8-27B-Q8_0.gguf"
    with open(mmproj, "wb") as f:                       # and reads the projector's size (a sparse file)
        f.truncate(629247008)
    for s in scen:
        d = bundles[s["bundle"]]
        dev_file, kfd_file = work / f"{s['name']}-devices.txt", work / f"{s['name']}-kfd.txt"
        dev_file.write_text("\n".join(s["devices"]) + "\n", encoding="utf-8")
        kfd_file.write_text("\n".join(s["kfd"]) + "\n", encoding="utf-8")
        tune = d / "autotune.txt"
        if tune.exists():
            sys.exit(f"{tune} exists; this script writes its own (move it away first)")
        if s.get("autotune"):
            tune.write_text("\n".join(s["autotune"]) + "\n", encoding="utf-8")
        # a clean environment for the launcher: none of this PC's own engine or GPU variables
        env = {k: v for k, v in os.environ.items() if not k.startswith(KEEP)}
        env.update({"KINTSUGI_TEST_DEVICES": str(dev_file), "KINTSUGI_TEST_KFD": str(kfd_file),
                    "KINTSUGI_TEST_PLATFORM": s.get("platform", "kfd"), "KINTSUGI_TEST_GLIBC": s.get("glibc", "2.39"),
                    "KINTSUGI_TEST_GLIBCXX": "1", "KINTSUGI_TEST_DISPLAY": str(s["display"]),
                    "KINTSUGI_TEST_MEMLOCK": s["memlock"], "KINTSUGI_MODEL": str(model), "KINTSUGI_MMPROJ": str(mmproj),
                    "KINTSUGI_VISION": s["vision"], "KINTSUGI_LAYER": "0"})
        if s.get("used_mib") is not None:
            env["KINTSUGI_TEST_USED_MIB"] = str(s["used_mib"])
        env.update(s.get("env") or {})
        try:
            r = subprocess.run(["bash", str(d / "start-server.sh"), "--dry-run", "--port", "18194"], env=env,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=120)
        finally:
            if s.get("autotune"):
                tune.unlink()
        # no local paths in the recording (it goes into the repo): placeholders for the folders, the home folder last
        out = [l.replace(str(d), f"<{s['bundle']} bundle>").replace(str(work), "<stand-ins>").replace(str(Path.home()), "~")
               for l in r.stdout.splitlines()]
        result["runs"][s["name"]] = {"exit": r.returncode, "out": out}
        kv = [l for l in out if l.startswith("kv ")] + [l for l in out if l.strip()][:1]
        print(f"{s['name']:<48} exit {r.returncode}  {kv[0] if kv else ''}")
Path(o.out).parent.mkdir(parents=True, exist_ok=True)
Path(o.out).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
print(f"wrote {o.out}")
