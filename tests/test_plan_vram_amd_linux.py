"""Checks the plugin's Linux AMD port against Cary Palmer's Kintsugi-27B amd-v1.0 Linux launcher (start-server.sh).

Linux AMD support is EXPERIMENTAL: nobody has run it on a real Linux AMD PC yet. What this test checks without one
(on Windows or Linux, no GPU, no model files):
  1. Hand-worked windows for three fake PCs (expect_window in tests/amd_scenarios_linux.json), the context-checkpoint
     rule (on only with `ulimit -l` unlimited, a setting of the user's own wins), the card choice next to an iGPU and
     with the user's own GPU list.
  2. The Linux readers on fake /sys and /proc folders: the kernel's GPU topology, the card's VRAM in use and display,
     the process listening on a port.
  3. tests/results/amd-dryrun-linux-v1.0.json (made by tests/amd_dryrun_linux.py from the launcher's own --dry-run, in
     a Linux container): every scenario against what the launcher itself printed (window, K/V type, fixed part,
     margin, card, free VRAM, HIP_VISIBLE_DEVICES, LLAMA_ARG_CTX_CHECKPOINTS, speed switches, every server argument).
  python tests/test_plan_vram_amd_linux.py
"""
import importlib.util, json, os, re, shutil, sys, tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
USER_VARS = ("HIP_VISIBLE_DEVICES", "CUDA_VISIBLE_DEVICES", "ROCR_VISIBLE_DEVICES", "GPU_DEVICE_ORDINAL")
for k in list(os.environ):            # this PC's own engine / GPU variables must not leak into the plan
    if k.startswith(("KINTSUGI_", "ESCHA_", "GGML_", "LLAMA_")) or k in USER_VARS:
        del os.environ[k]
ROOT = Path(tempfile.mkdtemp(prefix="hl27b-amd-linux-"))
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
BUILD = {  # BUILD.txt of the two amd-v1.0 Linux tarballs
    "rdna3": {"targets": "gfx1100;gfx1101", "family": "rdna3", "bundle_rdna3": "Kintsugi-27B-amd-v1.0-rdna3-linux-x86_64.tar.gz",
              "bundle_rdna4": "Kintsugi-27B-amd-v1.0-rdna4-linux-x86_64.tar.gz"},
    "rdna4": {"targets": "gfx1200;gfx1201", "family": "rdna4", "bundle_rdna3": "Kintsugi-27B-amd-v1.0-rdna3-linux-x86_64.tar.gz",
              "bundle_rdna4": "Kintsugi-27B-amd-v1.0-rdna4-linux-x86_64.tar.gz"},
}
fails = 0


def check(ok, msg):
    global fails
    fails += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {msg}")


def launch(vision):
    """kintsugi-launch.json as install/install.sh writes it on Linux (the binary without .exe)."""
    raw = (REPO / "config" / "kintsugi-amd-launch.json").read_text(encoding="utf-8").replace("/bin/llama-server.exe", "/bin/llama-server")
    j = json.loads(raw)
    j["vram_plan"] = {"engine": "kintsugi-amd", "vision": vision}
    return p._variant(p._expand(j), uncensored=False)


def short(args):          # paths -> file names, so the plugin's install paths compare with the launcher's
    return [Path(x).name if ("\\" in x or "/" in x) else x for x in args]


def run(sc):
    """The plugin's decision for one fake PC: (settings after the plan, gpu view, the server's effective variables)
    or (the RuntimeError text, None, None)."""
    saved = {k: os.environ.get(k) for k in (sc.get("env") or {})}
    os.environ.update(sc.get("env") or {})
    tune = BUNDLE / "autotune.txt"
    if sc.get("autotune"):
        tune.write_text("\n".join(sc["autotune"]) + "\n", encoding="utf-8")
    p._memlock = lambda: "" if sc["memlock"] == "unreadable" else sc["memlock"]
    try:
        nodes = [{"arch": line.split()[1], "render": None} for line in sc["kfd"]]
        archs, _ = p.amd_linux_archs(nodes, dict(os.environ))
        user_vis = " ".join(f"{v}={os.environ[v]}" for v in USER_VARS if os.environ.get(v))
        devs = "\n".join(sc.get("engine_devices") or sc["devices"])
        card = p.amd_pick_card(devs, BUILD[sc["bundle"]], "", user_vis, archs=archs)
        gpu = p.amd_linux_gpu_view(card, sc["used_mib"], headless=not sc["display"])
        s = p._apply_vram_plan(launch(sc["vision"]), gpu)
        eff = {k: s["env"].get(k) or os.environ.get(k) for k in ("HIP_VISIBLE_DEVICES", "LLAMA_ARG_CTX_CHECKPOINTS")}
        return s, gpu, eff
    except RuntimeError as e:
        return str(e), None, None
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        tune.unlink(missing_ok=True)


scen = json.loads((REPO / "tests" / "amd_scenarios_linux.json").read_text(encoding="utf-8"))["scenarios"]
results = {sc["name"]: run(sc) for sc in scen if not sc.get("launcher_only")}

# 1. hand-worked expectations
for sc in scen:
    if sc.get("expect_window"):
        s = results[sc["name"]][0]
        check(not isinstance(s, str) and (s["_plan"]["ctx"], s["_plan"]["kv"]) == (sc["expect_window"], sc["expect_kv"]),
              f"{sc['name']}: window {sc['expect_window']} {sc['expect_kv']} (worked out by hand)")
s, gpu, eff = results["lazm-7900xtx-desktop-memlock-8192"]
check(gpu["free"] == 23460 and gpu["dev"] == "ROCm0" and eff["HIP_VISIBLE_DEVICES"] == "0",
      "Lazm's PC: the RX 7900 XTX, not the iGPU; free = total - every program's use (23460); the engine sees only it")
check(eff["LLAMA_ARG_CTX_CHECKPOINTS"] == "0" and "checkpoints OFF" in s["_plan_note"], "ulimit -l 8192: context checkpoints off")
check(results["lazm-7900xtx-desktop-memlock-unlimited"][2]["LLAMA_ARG_CTX_CHECKPOINTS"] is None, "ulimit -l unlimited: checkpoints on")
check(results["rx9070xt-headless-vision-off-sysfs-unreadable"][2]["LLAMA_ARG_CTX_CHECKPOINTS"] == "0", "ulimit -l unreadable: off")
r = results["rx9070xt-users-own-checkpoints"]
check(r[2]["LLAMA_ARG_CTX_CHECKPOINTS"] == "32" and "LLAMA_ARG_CTX_CHECKPOINTS" not in r[0]["env"], "the user's own LLAMA_ARG_CTX_CHECKPOINTS wins")
r = results["rx7800xt-after-igpu"]
check(r[1]["dev"] == "ROCm1" and r[1]["engine_dev"] == "ROCm0" and r[2]["HIP_VISIBLE_DEVICES"] == "1", "iGPU first: ROCm1 chosen, HIP_VISIBLE_DEVICES=1")
r = results["rx7800xt-users-own-gpu-list"]
check(r[1]["arch"] == "gfx1101" and r[1]["hip_visible"] is None, "the user's own GPU list: renumbered, nothing hidden")
check("needs the RDNA4 bundle" in results["rdna4-card-rdna3-bundle"][0], "RDNA4 card, RDNA3 bundle: says which bundle")
for n in ("rx7600-not-supported", "radeon-8060s-igpu-only", "rx9060xt-busy-vision-gpu"):
    check(isinstance(results[n][0], str), f"{n}: refused ({results[n][0][:80]})")
check("Linux" in s["_plan_note"] and "all programs use 1100" in s["_plan_note"], "the plan line says Linux and every program's use")
wcard = p.amd_pick_card("  ROCm0: AMD Radeon RX 9070 XT (16304 MiB, 15700 MiB free)\nDevice 0: AMD Radeon RX 9070 XT, gfx1201, wave32, Integrated: 0", BUILD["rdna4"])
wgpu = p.amd_gpu_view(wcard, 600, [{"name": wcard["name"], "res": 2560}])
ws = p._apply_vram_plan(launch("gpu"), wgpu)
check(wgpu["os"] == "windows" and "Windows use 600" in ws["_plan_note"] and "checkpoints" not in ws["_plan_note"]
      and "LLAMA_ARG_CTX_CHECKPOINTS" not in ws["env"], "Windows: no checkpoint rule, the plan line as before")
check(p.amd_vmap(3, {"ROCR_VISIBLE_DEVICES": "2,1", "HIP_VISIBLE_DEVICES": "1"}) == [1], "ROCR then HIP list: ROCm0 = node 1")
check(p.amd_vmap(2, {"HIP_VISIBLE_DEVICES": "GPU-abc"}) is None, "a GPU list that is not numbers: taken as it is")
lf = launch("gpu"); lf["args"] += ["--ctx-checkpoints", "8"]
p._memlock = lambda: "8192"
check("LLAMA_ARG_CTX_CHECKPOINTS" not in p._apply_vram_plan(lf, results["rx9070xt-desktop"][1])["env"],
      "--ctx-checkpoints in the launch file wins")

# 2. the Linux readers, on fake /sys and /proc folders
sysfs = ROOT / "sys"
for i, props in enumerate(["cpu_cores_count 16\nsimd_count 0\ngfx_target_version 0",
                           "simd_count 12\ngfx_target_version 100306\ndrm_render_minor 128",
                           "simd_count 192\ngfx_target_version 110000\ndrm_render_minor 129"]):
    (sysfs / "class/kfd/kfd/topology/nodes" / str(i)).mkdir(parents=True)
    (sysfs / "class/kfd/kfd/topology/nodes" / str(i) / "properties").write_text(props + "\n")
dev = sysfs / "class/drm/renderD129/device"
(dev / "drm/card1/card1-DP-1").mkdir(parents=True); (dev / "drm/card1/card1-HDMI-A-1").mkdir(parents=True)
(dev / "mem_info_vram_used").write_text(str(1100 * 1048576) + "\n")
(dev / "drm/card1/card1-DP-1/status").write_text("disconnected\n")
(dev / "drm/card1/card1-HDMI-A-1/status").write_text("connected\n")
nodes = p.amd_kfd_nodes(sysfs)
check([n["arch"] for n in nodes] == ["gfx1036", "gfx1100"] and nodes[1]["render"] == "129",
      f"kernel topology: GPU nodes in order, gfx ids from gfx_target_version ({[n['arch'] for n in nodes]})")
card = p.amd_pick_card("  ROCm0: AMD Radeon Graphics (15616 MiB, 15000 MiB free)\n  ROCm1: AMD Radeon RX 7900 XTX (24560 MiB, 24484 MiB free)",
                       BUILD["rdna3"], archs=p.amd_linux_archs(nodes, {})[0])
v = p.amd_linux_view(card, 1, sysfs)
check((card["dev"], v["used_system"], v["free"], v["display"]) == ("ROCm1", 1100, 23460, True),
      "sysfs: VRAM every program uses, and the connected HDMI display")
(dev / "drm/card1/card1-HDMI-A-1/status").write_text("disconnected\n")
check(p.amd_linux_view(card, 1, sysfs)["display"] is False, "sysfs: no connected connector = headless")
check(p.amd_linux_view(card, 1, ROOT / "no-sys")["free"] == 24484, "sysfs unreadable: the engine's free figure")
sys2 = ROOT / "sys2"        # a GPU node without a gfx id before the card: the view counts nodes as the arch map does
for i, props in enumerate(["simd_count 12\ngfx_target_version 0\ndrm_render_minor 128",
                           "simd_count 192\ngfx_target_version 110000\ndrm_render_minor 129"]):
    (sys2 / "class/kfd/kfd/topology/nodes" / str(i)).mkdir(parents=True)
    (sys2 / "class/kfd/kfd/topology/nodes" / str(i) / "properties").write_text(props + "\n")
(sys2 / "class/drm/renderD129/device").mkdir(parents=True)
(sys2 / "class/drm/renderD129/device/mem_info_vram_used").write_text(str(700 * 1048576) + "\n")
check(p.amd_linux_archs(p.amd_kfd_nodes(sys2), {})[0] == {0: "gfx1100"}
      and p.amd_linux_view(card, 0, sys2)["used_system"] == 700, "a node without a gfx id: ROCm0 reads the card's own sysfs")
proc = ROOT / "proc"
(proc / "net").mkdir(parents=True)
hdr = "  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode\n"
(proc / "net/tcp").write_text(hdr + "   0: 0100007F:46B2 00000000:0000 0A 00000000:00000000 00:00000000 00000000  1000        0 55501 1\n"
                                     "   1: 0100007F:46B3 0100007F:C350 01 00000000:00000000 00:00000000 00000000  1000        0 55502 1\n")
(proc / "net/tcp6").write_text(hdr)
for pid, fds in (("4242", {"3": "socket:[55501]"}), ("777", {"5": "socket:[55502]"}), ("self", {})):
    (proc / pid / "fd").mkdir(parents=True)
    for fd in fds:
        (proc / pid / "fd" / fd).write_text("")
links = {str(proc / "4242/fd/3"): "socket:[55501]", str(proc / "777/fd/5"): "socket:[55502]"}
real_readlink = os.readlink
os.readlink = lambda path: links[str(path)] if str(path) in links else real_readlink(path)
try:
    check(p._listening_pid_linux(18098, proc) == 4242, "/proc: the process listening on 127.0.0.1:18098 (0x46B2)")
    check(p._listening_pid_linux(18099, proc) is None, "/proc: a connected (not listening) socket is not a server")
finally:
    os.readlink = real_readlink

# stopping a server that hangs in its shutdown (Lazm, #6): which process is ours, and when it has exited
for pid, comm, cmd, state in (("5001", "llama-server", ["llama-server", "-m", "x.gguf", "--port", "18094"], "S"),
                              ("5002", "llama-server", ["llama-server", "--port", "18093"], "D"),
                              ("5003", "python3", ["python3", "--port", "18094"], "S"),
                              ("5004", "llama-server", ["llama-server", "--port", "18094"], "Z")):
    (proc / pid).mkdir(parents=True, exist_ok=True)
    (proc / pid / "comm").write_text(comm + "\n")
    (proc / pid / "cmdline").write_bytes(b"\0".join(c.encode() for c in cmd) + b"\0")
    (proc / pid / "stat").write_text(f"{pid} ({comm}) {state} 1 {pid} {pid} 0 -1\n")
check(p._ours_linux(5001, 18094, proc) and not p._ours_linux(5001, 18093, proc),
      "/proc: a llama-server with --port 18094 is the server of port 18094, not of 18093")
check(not p._ours_linux(5003, 18094, proc) and not p._ours_linux(9999, 18094, proc),
      "/proc: another program, or no process, is not ours")
check(not p._gone(5001, proc) and not p._gone(5002, proc), "/proc: a running or stuck (D) process is not gone")
check(p._gone(5004, proc) and p._gone(9999, proc), "/proc: an exited (zombie) or missing process is gone")

# 3. against the launcher's own dry run, when it has been recorded
rec_file = REPO / "tests" / "results" / "amd-dryrun-linux-v1.0.json"
if rec_file.exists():
    rec = json.loads(rec_file.read_text(encoding="utf-8"))
    for b in ("rdna3", "rdna4"):
        check(all(rec["bundles"][b].get(k) == v for k, v in BUILD[b].items()), f"recorded BUILD.txt of {b} as above")
    for sc in scen:
        r = rec["runs"].get(sc["name"])
        if not r:
            check(False, f"dry run of {sc['name']} not recorded: run tests/amd_dryrun_linux.py"); continue
        out = "\n".join(r["out"])
        if sc.get("launcher_only"):
            check(r["exit"] != 0, f"dry run {sc['name']}: the launcher stops ({r['out'][0][:70] if r['out'] else ''})")
            continue
        s, gpu, eff = results[sc["name"]]
        if r["exit"] != 0:
            check(isinstance(s, str), f"dry run {sc['name']}: the launcher stops, and so does the plugin"); continue
        if isinstance(s, str):
            check(False, f"dry run {sc['name']}: the launcher starts, the plugin refused: {s}"); continue
        m = re.search(r"^kv\s+(\S+), window (\d+) tokens.*?fixed (\d+) MiB, margin (\d+) MiB", out, re.M)
        plan = s["_plan"]
        check(m and (m.group(1), int(m.group(2)), int(m.group(3)), int(m.group(4))) == (plan["kv"], plan["ctx"], plan["fixed"], plan["margin"]),
              f"dry run {sc['name']}: kv line {m.group(0) if m else None}")
        c = re.search(r"^card\s+(ROCm\d+): (.*), (gfx\w+), (\d+) MiB free", out, re.M)
        check(c and (c.group(1), c.group(2), c.group(3), int(c.group(4))) == (gpu["dev"], gpu["name"], gpu["arch"], gpu["free"]),
              f"dry run {sc['name']}: card {c.group(0) if c else None}")
        e = re.search(r"^env\s+HIP_VISIBLE_DEVICES=(\(not set\)|\S+) LLAMA_ARG_CTX_CHECKPOINTS=(\(not set\)|\S+)", out, re.M)
        check(bool(e), f"dry run {sc['name']}: env line recorded")
        rec_env = {"HIP_VISIBLE_DEVICES": None if not e or e.group(1) == "(not set)" else e.group(1),
                   "LLAMA_ARG_CTX_CHECKPOINTS": None if not e or e.group(2) == "(not set)" else e.group(2)}
        check(rec_env == eff, f"dry run {sc['name']}: {rec_env}")
        tl = re.search(r"^tune\s+(.*?); micro-batch", out, re.M)
        tune_txt = re.sub(r"\([^)]*\)", "", tl.group(1)) if tl else ""
        rec_tune = {k: v for k, v in (kv.split("=", 1) for kv in re.findall(r"\b([A-Z][A-Z0-9_]+=\S+)", tune_txt))
                    if not k.startswith("KINTSUGI_")}
        rd = re.search(r"; read (\S+);", re.search(r"^spec\s+(.*)$", out, re.M).group(1))
        rec_tune["GGML_ESCHA_PREFILL"] = rd.group(1)          # the prompt read the launcher ends up with
        got = {k: v for k, v in s["env"].items() if k in rec_tune}
        check(got == rec_tune, f"dry run {sc['name']}: speed switches {rec_tune}")
        al = re.search(r"^args\s+(.*)$", out, re.M)
        # start-server.sh prints ${ARGS[*]}: no quotes (the recording's "<rdna3 bundle>" placeholder has a space)
        toks = al.group(1).replace(" bundle>", "_bundle>").split() if al else []
        drop = [i for i, t in enumerate(toks) if t in ("--host", "--port")]
        toks = [t for i, t in enumerate(toks) if i not in drop and i - 1 not in drop]
        check(short(toks) == " ".join(short(s["args"])).split(), f"dry run {sc['name']}: every server argument")
else:
    print("note tests/results/amd-dryrun-linux-v1.0.json not recorded yet (tests/amd_dryrun_linux.py): hand-worked checks only")

shutil.rmtree(ROOT, ignore_errors=True)
print("all passed" if not fails else f"{fails} failed")
sys.exit(1 if fails else 0)
