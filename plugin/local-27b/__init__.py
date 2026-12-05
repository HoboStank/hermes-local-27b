"""Local 27B models for Hermes — a model-provider plugin that runs Qwen3.8-27B builds on this PC on demand.

Four entries in the Hermes model picker, all with vision and a 262,144-token context. The plain entries run the model
as published; the "uncensored" entries add alesha-pro's refusal-direction vector (--control-vector, --cvec-mode project):
  * "Mirai (local)"                 provider mirai-plain     model mirai-vision                engine: Cary Palmer's mirai-s-ada
  * "Mirai (local, uncensored)"     provider mirai-local     model mirai-uncensored-vision
  * "Kintsugi (local)"              provider kintsugi-plain  model kintsugi-vision             engine: Cary Palmer's Kintsugi-27B
  * "Kintsugi (local, uncensored)"  provider kintsugi-local  model kintsugi-uncensored-vision
(The uncensored entries keep the provider names of plugin 2.x, so existing sessions keep what they had.)

How it works
  * Both entries of a model share one launch file and one server port. The launch file lists the vector; the plain
    entry starts the server without it. Switching between the two entries of one model restarts its server (15-60 s).
  * Before every request Hermes builds for one of these providers, the plugin makes sure that model's server is
    running (started hidden, no window, from <name>-launch.json) and waits until it answers.
  * Only one of the two may be on the GPU (each needs ~20 GB of the 32 GB card): starting one first stops the other
    model's server. The stopped one starts again by itself the next time it is used.
  * Smaller cards (12-24 GB): a launch file with a "vram_plan" block is sized to the card each time the server
    starts, with the formulas of Cary Palmer's own launchers (mirai-s-ada start-server.ps1, Kintsugi-27B v1.2.5
    start-server.ps1): the first part of the context stays in VRAM, the rest in system RAM (tiered K/V cache).
  * AMD Radeon cards (EXPERIMENTAL, not yet tested on a real AMD card): Kintsugi only, with Cary's AMD bundle
    (amd-v1.0). A "vram_plan" with engine "kintsugi-amd" is sized with the rules of that bundle's start-server.ps1:
    the whole window in VRAM, the card chosen as his launcher chooses it, the family's speed switches.
  * Linux with an AMD Radeon card (EXPERIMENTAL, not yet run on a real Linux AMD PC): the same, with the Linux files of
    that release and the rules of its start-server.sh (the card's architecture from the kernel's GPU topology, the VRAM
    every program uses from sysfs, context checkpoints only when the locked-memory limit is unlimited). On Windows
    nothing of this runs: every Linux branch below checks os.name or the card view's "os".
  * Idle handling is the engine's own: after `sleep_idle_seconds` without requests a server unloads its model and frees
    GPU memory; the next request reloads it automatically.

Folder: see _find_root()  — launch files, logs\\, state\\ (key, PIDs, locks).
Standard library only. Nothing here touches the local-model-workbench.
"""

from __future__ import annotations

import json
import logging
import math
import os
import re
import secrets
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

try:
    from providers import register_provider
    from providers.base import ProviderProfile
except ImportError:          # imported outside Hermes (tests/small_card_test.py): no registration
    register_provider = None
    ProviderProfile = object

logger = logging.getLogger("hermes.plugins.mirai_local")

def _find_root() -> Path:
    """Install folder: $HERMES_LOCAL_27B_ROOT, else root.txt beside this file (written by the installer),
    else %USERPROFILE%\\hermes-local-27b."""
    env = os.environ.get("HERMES_LOCAL_27B_ROOT") or os.environ.get("MIRAI_LOCAL_ROOT")
    if env:
        return Path(env)
    marker = Path(__file__).with_name("root.txt")
    if marker.exists():
        return Path(marker.read_text(encoding="utf-8").strip())
    return Path.home() / "hermes-local-27b"


ROOT = _find_root()
STATE = ROOT / "state"

# provider name -> (launch file, display name, picker description, uncensored). Picker order: plain first.
MODELS: dict[str, tuple[str, str, str, bool]] = {
    "mirai-plain": ("mirai-launch.json", "Mirai (local)",
                    "Mirai S 27B on this PC: vision, 262K context. Starts on first message.", False),
    "mirai-local": ("mirai-launch.json", "Mirai (local, uncensored)",
                    "Mirai S 27B on this PC with alesha-pro's refusal vector: vision, 262K context. "
                    "Starts on first message.", True),
    "kintsugi-plain": ("kintsugi-launch.json", "Kintsugi (local)",
                       "Kintsugi 27B on this PC: vision, 262K context. Starts on first message.", False),
    "kintsugi-local": ("kintsugi-launch.json", "Kintsugi (local, uncensored)",
                       "Kintsugi 27B on this PC with alesha-pro's refusal vector: vision, 262K context. "
                       "Starts on first message.", True),
}
_VECTOR_FLAGS = ("--control-vector", "--cvec-mode")      # each takes one value

_locks = {launch: threading.Lock() for launch, *_ in MODELS.values()}   # one per server (both entries share it)
_last_ok: dict[str, float] = {name: 0.0 for name in MODELS}
_ALIVE_CACHE_S = 5.0
_IS_WIN = os.name == "nt"
_NO_WINDOW = 0x08000000 if _IS_WIN else 0


# ── settings ────────────────────────────────────────────────────────────────

def _expand(value: Any) -> Any:
    if isinstance(value, str):
        return value.replace("{root}", str(ROOT)).replace("/", os.sep) if "{root}" in value else value
    if isinstance(value, list):
        return [_expand(v) for v in value]
    if isinstance(value, dict):
        return {k: _expand(v) for k, v in value.items()}
    return value


def _load(launch: str) -> dict[str, Any]:
    with open(ROOT / launch, encoding="utf-8") as f:
        return _expand(json.load(f))


def _variant(s: dict[str, Any], uncensored: bool) -> dict[str, Any]:
    """The launch settings for one picker entry: as listed (uncensored), or without the vector and its mode (plain)."""
    s = {**s, "_variant": "uncensored" if uncensored else "plain"}
    if not uncensored:
        args, out, i = list(s.get("args") or []), [], 0
        while i < len(args):
            if args[i] in _VECTOR_FLAGS:
                i += 2
                continue
            out.append(args[i]); i += 1
        s["args"] = out
        if "model_alias" in s:
            s["model_alias"] = s["model_alias"].replace("uncensored-", "")
    return s


def _settings(provider: str) -> dict[str, Any]:
    launch, _, _, uncensored = MODELS[provider]
    return _variant(_load(launch), uncensored)


def _ctx(s: dict[str, Any]) -> int:
    """Context window of a launch file: vram_plan.ctx, else the -c argument, else 262144."""
    if isinstance(s.get("vram_plan"), dict) and s["vram_plan"].get("ctx"):
        return int(s["vram_plan"]["ctx"])
    a = s.get("args") or []
    return int(a[a.index("-c") + 1]) if "-c" in a else 262144


# ── fitting smaller cards (vram_plan) ───────────────────────────────────────
# Ported from Cary Palmer's launchers, which measured every constant below:
#   mirai-s-ada start-server.ps1 (bundle-20261120), "Tiered KV sizing"
#   Kintsugi-27B v1.2.5 start-server.ps1, "VRAM line"
_MiB = 1 << 20
_HALF = {"q8_0": 17408, "q5_1": 12288, "q5_0": 11264, "q4_0": 9216, "q3_0": 7168, "f16": 32768}  # K or V, per cell


def _gpu_info() -> dict[str, Any]:
    q = subprocess.run(["nvidia-smi", "--query-gpu=memory.total,memory.used,memory.free,display_active",
                        "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=20,
                       creationflags=_NO_WINDOW).stdout.splitlines()[0].split(",")
    reserved = 512                          # Cary's fallback when nvidia-smi doesn't show it
    try:
        fb = False
        for line in subprocess.run(["nvidia-smi", "-q", "-d", "MEMORY", "-i", "0"], capture_output=True, text=True,
                                   timeout=20, creationflags=_NO_WINDOW).stdout.splitlines():
            if "FB Memory Usage" in line:
                fb = True
            elif fb and line.strip().startswith("Reserved"):
                reserved = int(line.split(":")[1].split()[0]); break
            elif fb and "Memory Usage" in line:
                break
    except Exception:
        pass
    return {"total": int(q[0]), "used": int(q[1]), "free": int(q[2]),
            "display": q[3].strip().lower() == "enabled", "reserved": reserved}


def _ram_free_mib() -> int | None:
    if not _IS_WIN:
        try:            # Linux: MemAvailable, in KiB
            for line in Path("/proc/meminfo").read_text().splitlines():
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) // 1024
        except (OSError, ValueError, IndexError):
            pass
        return None
    import ctypes

    class MS(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
    m = MS(); m.dwLength = ctypes.sizeof(MS)
    return int(m.ullAvailPhys // _MiB) if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)) else None


def _arg_value(args: list[str], flag: str) -> str | None:
    return args[args.index(flag) + 1] if flag in args else None


def _set_arg(args: list[str], flag: str, value: str | None = None) -> None:
    if flag in args:
        if value is not None:
            args[args.index(flag) + 1] = value
    else:
        args.extend([flag] if value is None else [flag, value])


def plan_vram(s: dict[str, Any], gpu: dict[str, Any]) -> dict[str, Any]:
    """How many K/V cells of the window fit in VRAM on this card, and the settings that go with it."""
    vp = s["vram_plan"]
    if vp["engine"] == "kintsugi-amd":
        return plan_vram_amd(s, gpu)
    args = s["args"]
    ctx = int(vp.get("ctx", 262144))
    kv = vp.get("kv", "q8_0")
    cell = 2 * _HALF[kv]
    mmproj = _arg_value(args, "--mmproj")
    mm_bytes = Path(mmproj).stat().st_size if mmproj and Path(mmproj).exists() else 0
    vision = vp.get("vision", "auto")
    if vp["engine"] == "mirai":
        vision = "gpu" if vision == "gpu" else "cpu"            # Cary's default: the encoder on the CPU
        margin = int(vp.get("margin_mib") or (1300 if gpu["display"] else 800))
        # 8,220 resident weights (token embedding stays in RAM) + 4 replay snapshots x 8 + 664 draft context
        # + 44 packed mask at micro-batch 1024 - 188 shared pool
        fixed = 8220 + 8 * 4 + 664 + 44 - 188 + (mm_bytes // _MiB if vision == "gpu" else 0)
        budget = (gpu["free"] - margin - fixed) * _MiB - ctx * cell / 16
        cells = int(budget // (cell * 15 / 16) // 256 * 256)
        ceiling = None
        floor_cells = 8192
    else:
        if vision == "auto":
            vision = "gpu" if gpu["total"] >= 15500 and mm_bytes else "cpu"
        model = _arg_value(args, "-m")
        head = round(((Path(model).stat().st_size if model and Path(model).exists() else 10546686688) - 10546686688) / _MiB)
        vis = 852 + round((mm_bytes - 629247008) / _MiB) if vision == "gpu" else 0
        fixed = 9473 + head - 606 + vis                         # two-stage head (LLAMA_HEAD2=512) saves 606
        growth = 222 + (512 if vision == "gpu" else 0)
        margin = int(vp.get("margin_mib") or (600 if gpu["display"] else 250))
        ceiling = min(int(gpu["total"] * 0.977), gpu["total"] - gpu["reserved"] - 8)
        budget = (min(gpu["total"], ceiling) - gpu["used"] - margin - fixed - growth) * _MiB - ctx * cell / 16
        cells = int(min(ctx, max(3328, budget // (cell * 15 / 16) // 256 * 256)))
        floor_cells = 3328
    host_mib = int(max(0, ctx - cells) * cell / _MiB) + (1288 if vp["engine"] == "kintsugi" else 0)
    return {"engine": vp["engine"], "ctx": ctx, "kv": kv, "cells": min(cells, ctx), "vision": vision, "fixed": fixed,
            "margin": margin, "ceiling": ceiling, "ok": cells >= floor_cells, "host_mib": host_mib,
            "gpu": gpu}


def _apply_vram_plan(s: dict[str, Any], gpu: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return a copy of the launch settings sized to this card (no-op without a vram_plan block)."""
    if not isinstance(s.get("vram_plan"), dict):
        return s
    s = {**s, "args": list(s["args"]), "env": dict(s.get("env") or {})}
    if s["vram_plan"]["engine"] == "kintsugi-amd":
        return _apply_vram_plan_amd(s, gpu or _amd_gpu_info(s))
    p = plan_vram(s, gpu or _gpu_info())
    if not p["ok"]:
        raise RuntimeError(
            f"{s.get('name')}: not enough free video memory to start ({p['gpu']['free']} MiB free of {p['gpu']['total']}). "
            f"Close games or other AI apps (LM Studio, Ollama, another Hermes model) and send the message again.")
    a = s["args"]
    _set_arg(a, "-c", str(p["ctx"]))
    _set_arg(a, "-ctk", p["kv"]); _set_arg(a, "-ctv", p["kv"])
    if p["cells"] < p["ctx"] or p["engine"] == "kintsugi":
        _set_arg(a, "--kv-vram-cells", str(p["cells"]))
        if p["engine"] == "mirai" and p["cells"] < p["ctx"]:
            _set_arg(a, "--spec-draft-n-max-tail", "4")           # replay rollback: 8 MiB per tail token
    if p["vision"] == "cpu" and "--mmproj" in a:
        _set_arg(a, "--no-mmproj-offload")
    if p["ceiling"]:
        s["env"]["GGML_CUDA_DEDICATED_CEILING_MIB"] = str(p["ceiling"])
    ram = _ram_free_mib()
    note = (f"vram plan: {p['engine']} on {p['gpu']['total']} MiB card ({p['gpu']['free']} free): window {p['ctx']} {p['kv']}, "
            f"{p['cells']} cells in VRAM, {p['host_mib']} MiB in system RAM, vision on {p['vision'].upper()}, "
            f"fixed {p['fixed']} MiB, margin {p['margin']} MiB")
    if ram is not None and p["host_mib"] > ram + 2048:
        note += f"; WARNING only {ram} MiB of RAM free, close other programs"
    s["_plan_note"] = note
    logger.info(note)
    return s


# ── AMD Radeon (EXPERIMENTAL: not yet tested on a real AMD card) ────────────
# Ported from Cary Palmer's Kintsugi-27B amd-v1.0 start-server.ps1 (the same file in the RDNA3 and RDNA4 zips). On AMD
# the whole chat window stays in VRAM: there is no tiered K/V cache, no two-stage head and no dedicated-memory ceiling,
# so none of the CUDA constants above apply. tests/test_plan_vram_amd.py checks this port against that launcher's
# own -DryRun (tests/results/amd-dryrun-v1.0.json). Mirai's engine is CUDA-only: AMD PCs get Kintsugi only.
_AMD_FIXED = 11558                                  # 10,058 MiB file + 1,500 MiB compute, drafting and ROCm buffers
_AMD_PER_TOKEN = {"q8_0": 36992, "q4_0": 19584}      # K/V bytes per token of the window (17 layers x 2 x 4 x 256)
_AMD_DRAFT_KV = 2176                                  # MTP draft cache per token (one layer, q8_0)
_AMD_MIN_WINDOW = 16384
_AMD_BAKED = {  # the family's speed switches when there is no autotune.txt (Cary's KINTSUGI_BAKED=1 default)
    "rdna3": {"GGML_ESCHA_PREFILL": "i8", "GGML_ESCHA_HIP_I8": "1", "GGML_ESCHA_HIP_READ": "fused", "GGML_HIP_GDN_MMA": "1"},
    "rdna4": {"GGML_ESCHA_PREFILL": "i8", "GGML_ESCHA_HIP_I8": "1", "GGML_ESCHA_HIP_READ": "fused", "GGML_ESCHA_HIP_FUSE": "1"},
}
_AMD_TUNE_KEYS = ("GGML_ESCHA_HIP_GEMV", "GGML_ESCHA_HIP_GEMM", "GGML_ESCHA_HIP_FUSE", "GGML_ESCHA_PREFILL",
                  "GGML_ESCHA_HIP_I8", "GGML_HIP_FA_MMA256", "GGML_HIP_GDN_MMA", "GGML_HIP_BLAS_WS",
                  "ROCBLAS_USE_HIPBLASLT", "KINTSUGI_UB", "GGML_CUDA_DISABLE_GRAPHS", "KINTSUGI_DRAFT",
                  "GGML_ESCHA_HIP_DEC", "GGML_ESCHA_HIP_U", "GGML_ESCHA_HIP_T", "GGML_ESCHA_HIP_WARPS",
                  "GGML_ESCHA_HIP_FUSE_GEMV", "GGML_ESCHA_HIP_READ")
_AMD_USER_VIS = ("HIP_VISIBLE_DEVICES", "CUDA_VISIBLE_DEVICES", "ROCR_VISIBLE_DEVICES", "GPU_DEVICE_ORDINAL")
_AMD_SPEC_FLAGS = ("--spec-type", "--spec-draft-n-max", "--spec-draft-n-max-tail", "-ctkd", "-ctvd",
                   "--spec-lookup-n-max", "--spec-draft-window")     # each takes one value
_IGPU_ARCH = re.compile(r"^gfx(90c|902|909|1013|1033|1035|1036|1037|1103|115[0-9a-f])$", re.I)
_IGPU_NAME = re.compile(r"Radeon(\(TM\))?( \d+M)? Graphics\s*$", re.I)


def amd_family(arch: str) -> str:
    a = arch.lower()
    return "rdna4" if a in ("gfx1200", "gfx1201") else "rdna3" if a in ("gfx1100", "gfx1101") else "none"


def amd_build_info(bundle: Path) -> dict[str, str]:
    """BUILD.txt of an AMD bundle: "targets gfx1100;gfx1101", "family rdna3", "bundle_rdna4 <zip name>", ..."""
    out: dict[str, str] = {}
    try:
        for line in (bundle / "BUILD.txt").read_text(encoding="utf-8", errors="replace").splitlines():
            m = re.match(r"^(\S+) (.*)$", line)
            if m:
                out[m.group(1)] = m.group(2)
    except OSError:
        pass
    return out


def amd_pick_card(devs: str, build: dict[str, str], device: str = "", user_vis: str = "",
                  archs: dict[int, str] | None = None) -> dict[str, Any]:
    """The card Cary's launcher would choose from the engine's device list (llama-server --list-devices + kintsugi-gpus):
    a discrete card this bundle has code for, the most VRAM in total, then the most free. Raises RuntimeError with his
    messages when there is none. archs (Linux): ROCm index -> gfx id from the kernel's GPU topology (amd_linux_archs),
    used in place of the "Device N: ..., gfxNNNN" lines, as start-server.sh does."""
    targets = [t.lower() for t in (build.get("targets") or "").split(";") if t]
    family = build.get("family", "")
    linux = archs is not None
    if re.search(r"failed to initialize ROCm|no ROCm-capable device", devs, re.I):
        raise RuntimeError(
            "Kintsugi: the engine found no usable AMD GPU (the ROCm runtime saw none). Check that the amdgpu driver is "
            "loaded and that you are in the render and video groups; the card must be a Radeon RX 7000 / 9000 or Radeon "
            "PRO W7000 / AI PRO card." if linux else
            "Kintsugi: the engine found no usable AMD GPU. Update AMD Software: Adrenalin Edition to the "
            "newest version; the card must be a Radeon RX 7000 / 9000 or Radeon PRO W7000 / AI PRO card.")
    arch: dict[int, str] = dict(archs or {})
    integ: set[int] = set()
    for line in ([] if linux else devs.splitlines()):
        m = re.search(r"^\s*Device (\d+): .*?, (gfx[0-9a-f]+)", line, re.I)
        if m:
            arch[int(m.group(1))] = m.group(2)
            if re.search(r"Integrated: 1\b", line, re.I):
                integ.add(int(m.group(1)))
    cards = []
    for line in devs.splitlines():
        m = re.search(r"^\s*ROCm(\d+): (.*) \((\d+) MiB, (\d+) MiB free\)", line, re.I)
        if m:
            i, a = int(m.group(1)), arch.get(int(m.group(1)), "unknown")
            cards.append({"dev": f"ROCm{i}", "name": m.group(2), "total": int(m.group(3)), "engine_free": int(m.group(4)),
                          "arch": a, "integrated": i in integ or bool(_IGPU_ARCH.match(a)) or bool(_IGPU_NAME.search(m.group(2)))})
    if device:
        best = next((c for c in cards if c["dev"].lower() == device.lower()), None)
        if not best:
            raise RuntimeError(f"Kintsugi: vram_plan device {device}: no such device. The engine sees: "
                               + ", ".join(f"{c['dev']} {c['name']} ({c['arch']})" for c in cards))
        if best["arch"].lower() not in targets:
            raise RuntimeError(f"Kintsugi: {device} is a {best['arch']} card: this bundle ({family}) has code for "
                               f"{';'.join(targets)} only.")
    else:
        ok = [c for c in cards if c["arch"].lower() in targets and not c["integrated"]]
        best = sorted(ok, key=lambda c: (-c["total"], -c["engine_free"]))[0] if ok else None
    if not best:
        if cards and not arch:
            raise RuntimeError("Kintsugi: the engine lists GPUs but no GPU architecture could be read " + (
                "(the kernel's GPU topology, /sys/class/kfd, is missing or unreadable: is the amdgpu driver loaded?)."
                if linux else "(bin\\kintsugi-gpus.exe is missing or failed). Run the installer again."))
        if cards:
            fams = {amd_family(c["arch"]) for c in cards}
            need = [f for f in ("rdna3", "rdna4") if f in fams and f != family]
            raise RuntimeError(f"Kintsugi: no card this bundle can run (it has code for {family}). Found: "
                               + ", ".join(f"{c['name']} ({c['arch']})" for c in cards)
                               + (f". Your card needs the {need[0].upper()} bundle: run the installer again." if need else
                                  ". Cards outside RDNA3 / RDNA4 (RX 6000, RX 7600, integrated Radeon) are not supported."))
        raise RuntimeError("Kintsugi: the engine lists no AMD card.")
    hip_visible, engine_dev = None, best["dev"]
    if not user_vis and (len(cards) >= 2 or device):     # the engine then sees only the chosen card, as ROCm0
        hip_visible, engine_dev = best["dev"][4:], "ROCm0"
    return {**best, "engine_dev": engine_dev, "hip_visible": hip_visible, "cards": len(cards),
            "family": family, "targets": targets}


def _amd_windows_view() -> dict[str, Any]:
    """Windows' side of Cary's free-VRAM rule: the largest dedicated use of any GPU adapter (GPU counters, MiB), and the
    AMD display adapters with their current resolution (a resolution = a display is attached)."""
    ps = ("$o=@{used=0;vc=$null};"
          "try{$s=(Get-Counter '\\GPU Adapter Memory(*)\\Dedicated Usage' -ErrorAction Stop).CounterSamples;"
          "$o.used=[int](($s|Measure-Object CookedValue -Maximum).Maximum/1MB)}catch{};"
          "try{$o.vc=@(Get-CimInstance Win32_VideoController -ErrorAction Stop|Where-Object{$_.PNPDeviceID -match 'VEN_1002'}|"
          "ForEach-Object{@{name=$_.Name;res=[int]$_.CurrentHorizontalResolution}})}catch{};"
          "$o|ConvertTo-Json -Compress -Depth 3")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True,
                             text=True, timeout=60, creationflags=_NO_WINDOW).stdout
        j = json.loads(out.strip() or "{}")
        vc = j.get("vc")
        return {"used": int(j.get("used") or 0), "vc": None if vc is None else (vc if isinstance(vc, list) else [vc])}
    except Exception:
        return {"used": 0, "vc": None}


def amd_gpu_view(card: dict[str, Any], used: int, vc: list[dict[str, Any]] | None) -> dict[str, Any]:
    """The card as plan_vram_amd sees it: free = the smaller of the engine's figure and (total - Windows' use)."""
    mine = [v for v in (vc or []) if str(v.get("name", "")).lower() == card["name"].lower()]
    headless = vc is not None and bool(mine) and not any(int(v.get("res") or 0) > 0 for v in mine)
    return {**card, "vendor": "amd", "os": "windows", "used_windows": used,
            "free": min(card["engine_free"], card["total"] - used), "display": not headless}


# ── AMD Radeon on Linux (EXPERIMENTAL: not yet run on a real Linux AMD PC) ───
# Ported from start-server.sh of the same release's Linux tarballs (the same file in rdna3 and rdna4). The window rules
# are those of Windows (plan_vram_amd); what differs is where the facts come from: the gfx id of each GPU from the
# kernel driver's topology (/sys/class/kfd), the VRAM used by every program and the display from the card's sysfs
# folder, and context checkpoints follow the locked-memory limit (Cary's issue #11, found by Lazm).
# tests/test_plan_vram_amd_linux.py checks this against that launcher's own --dry-run.
_SYSFS = Path("/sys")


def amd_kfd_nodes(sysfs: Path | None = None) -> list[dict[str, Any]]:
    """GPU nodes of the kernel topology in the order the ROCm runtime numbers them: [{"arch": "gfx1100" or None,
    "render": <drm_render_minor> or None}, ...] (start-server.sh kfd_archs and kfd_drm: nodes with simd_count > 0)."""
    root = (sysfs or _SYSFS) / "class" / "kfd" / "kfd" / "topology" / "nodes"
    try:
        dirs = sorted((d for d in root.iterdir() if d.name.isdigit()), key=lambda d: int(d.name))
    except OSError:
        return []
    nodes = []
    for d in dirs:
        try:
            props = dict(line.split(None, 1) for line in (d / "properties").read_text().splitlines() if " " in line.strip())
            simd, v = int(props.get("simd_count", 0)), int(props.get("gfx_target_version", 0))
        except (OSError, ValueError):
            continue
        if simd > 0:
            nodes.append({"arch": "gfx%d%x%x" % (v // 10000, (v // 100) % 100, v % 100) if v > 0 else None,
                          "render": props.get("drm_render_minor", "").strip() or None})
    return nodes


def amd_vmap(n: int, env: dict[str, str]) -> list[int] | None:
    """With a GPU list of the user's own, the runtime numbers the listed GPUs 0, 1, ...: ROCm index -> topology index
    (start-server.sh vmap_make: ROCR_VISIBLE_DEVICES first, then HIP / CUDA_VISIBLE_DEVICES / GPU_DEVICE_ORDINAL).
    None when there is no list, or it is not plain numbers (then the numbers are taken as they are)."""
    lst = list(range(n))
    if env.get("ROCR_VISIBLE_DEVICES"):
        parts = env["ROCR_VISIBLE_DEVICES"].replace(",", " ").split()
        if not all(x.isdigit() for x in parts):
            return None
        lst = [int(x) for x in parts]
    x = env.get("HIP_VISIBLE_DEVICES") or env.get("CUDA_VISIBLE_DEVICES") or env.get("GPU_DEVICE_ORDINAL")
    if x:
        parts = x.replace(",", " ").split()
        if not all(i.isdigit() for i in parts):
            return None
        lst = [lst[int(i)] for i in parts if int(i) < len(lst)]
    return lst or None


def amd_linux_archs(nodes: list[dict[str, Any]], env: dict[str, str]) -> tuple[dict[int, str], list[int] | None]:
    """ROCm index -> gfx id as the engine numbers the GPUs (renumbered by a GPU list of the user's own), and the map."""
    archs = [nd["arch"] for nd in nodes if nd["arch"]]
    vm = amd_vmap(len(archs), env) if any(env.get(v) for v in _AMD_USER_VIS) else None
    if vm:
        return {i: archs[p] for i, p in enumerate(vm) if p < len(archs)}, vm
    return dict(enumerate(archs)), None


def amd_linux_gpu_view(card: dict[str, Any], used: int | None, headless: bool) -> dict[str, Any]:
    """The card as plan_vram_amd sees it on Linux: free = the smaller of the engine's figure and (total - the VRAM every
    program uses, sysfs mem_info_vram_used); the desktop reserve only when a display is connected to the card."""
    free = card["engine_free"]
    if used is not None and card["total"] > 0 and card["total"] - used < free:
        free = card["total"] - used
    return {**card, "vendor": "amd", "os": "linux", "used_system": used, "free": free, "display": not headless}


def amd_linux_view(card: dict[str, Any], phys: int, sysfs: Path | None = None) -> dict[str, Any]:
    """Reads the card's sysfs folder (from the GPU node's drm_render_minor), as start-server.sh does."""
    sysfs = sysfs or _SYSFS
    nodes = [nd for nd in amd_kfd_nodes(sysfs) if nd["arch"]]   # numbered as amd_linux_archs numbers them
    dev = None
    if 0 <= phys < len(nodes) and nodes[phys]["render"]:
        d = sysfs / "class" / "drm" / f"renderD{nodes[phys]['render']}" / "device"
        if d.exists():
            dev = d.resolve()
    used, headless = None, True
    if dev:
        try:
            used = int((dev / "mem_info_vram_used").read_text().strip()) // _MiB
        except (OSError, ValueError):
            pass
        for st in dev.glob("drm/card*/card*-*/status"):
            try:
                if st.read_text().strip() == "connected":
                    headless = False
                    break
            except OSError:
                pass
    return amd_linux_gpu_view(card, used, headless)


def _memlock() -> str:
    """The locked-memory limit this process (and so the server it starts) has: "unlimited", KiB, or "" if unreadable."""
    try:
        import resource
        soft = resource.getrlimit(resource.RLIMIT_MEMLOCK)[0]
        return "unlimited" if soft == resource.RLIM_INFINITY else str(soft // 1024)
    except Exception:
        return ""


def _amd_checkpoints(args: list[str], env: dict[str, str]) -> str:
    """Native Linux: context checkpoints stay on only when the locked-memory limit is unlimited (amd-rc3, #11); with a
    limit, a checkpoint copy can stop the server in a long read. Your own LLAMA_ARG_CTX_CHECKPOINTS wins."""
    ml = _memlock()
    ml_txt = "unlimited" if ml == "unlimited" else f"{ml} KiB" if ml else "unknown"
    mine = os.environ.get("LLAMA_ARG_CTX_CHECKPOINTS") or env.get("LLAMA_ARG_CTX_CHECKPOINTS")
    if mine:
        return f"checkpoints: LLAMA_ARG_CTX_CHECKPOINTS={mine} (your setting; locked-memory limit {ml_txt})"
    if any(a in ("-ctxcp", "--ctx-checkpoints", "--swa-checkpoints") for a in args):
        return f"checkpoints: as set in the launch file (locked-memory limit {ml_txt})"
    if ml == "unlimited":
        return "checkpoints on (locked-memory limit unlimited)"
    env["LLAMA_ARG_CTX_CHECKPOINTS"] = "0"
    return (f"checkpoints OFF: the locked-memory limit of Hermes is {ml_txt} (ulimit -l), so an edited conversation is "
            f"read again from the start; to turn them on, raise it to unlimited (docs/OTHER-GPUS.md, Linux) and restart")


def _amd_gpu_info(s: dict[str, Any]) -> dict[str, Any]:
    exe = Path(s["binary"])
    if not exe.exists():
        raise FileNotFoundError(f"engine not found: {exe}")
    bin_dir = exe.parent
    env = dict(os.environ)
    env.update({k: str(v) for k, v in (s.get("env") or {}).items() if k.endswith("_TENSILE_LIBPATH")})
    env["PATH"] = str(bin_dir) + os.pathsep + env.get("PATH", "")
    if not _IS_WIN:         # Linux: the engine and the ROCm runtime are in bin/
        env["LD_LIBRARY_PATH"] = str(bin_dir) + (os.pathsep + env["LD_LIBRARY_PATH"] if env.get("LD_LIBRARY_PATH") else "")
        try:
            devs = subprocess.run([str(exe), "--list-devices"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  text=True, errors="replace", timeout=60, env=env, cwd=str(bin_dir)).stdout
        except Exception as e:
            devs = str(e)
        user_vis = " ".join(f"{v}={os.environ[v]}" for v in _AMD_USER_VIS if os.environ.get(v))
        archs, vm = amd_linux_archs(amd_kfd_nodes(), dict(os.environ))
        card = amd_pick_card(devs, amd_build_info(bin_dir.parent), str(s["vram_plan"].get("device") or ""), user_vis,
                             archs=archs)
        idx = int(card["dev"][4:])
        return amd_linux_view(card, vm[idx] if vm and idx < len(vm) else idx)
    devs = []
    for cmd in ([str(exe), "--list-devices"], [str(bin_dir / "kintsugi-gpus.exe")]):
        try:
            devs.append(subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace",
                                       timeout=60, env=env, cwd=str(bin_dir), creationflags=_NO_WINDOW).stdout)
        except Exception as e:
            devs.append(str(e))
    user_vis = " ".join(f"{v}={os.environ[v]}" for v in _AMD_USER_VIS if os.environ.get(v))
    card = amd_pick_card("\n".join(devs), amd_build_info(bin_dir.parent),
                         str(s["vram_plan"].get("device") or ""), user_vis)
    win = _amd_windows_view()
    return amd_gpu_view(card, win["used"], win["vc"])


def plan_vram_amd(s: dict[str, Any], gpu: dict[str, Any]) -> dict[str, Any]:
    """Cary's AMD "window and K/V type" rule: everything in VRAM, the largest window that fits (at most 262,144)."""
    vp, args = s["vram_plan"], s["args"]
    mmproj = _arg_value(args, "--mmproj")
    mm_bytes = Path(mmproj).stat().st_size if mmproj and Path(mmproj).exists() else None
    want = str(vp.get("vision", "auto")).lower()
    vision = ("gpu" if mm_bytes is not None else "off") if want == "auto" else want
    if vision in ("gpu", "cpu") and mm_bytes is None:
        vision = "off"
    display_mib = int(vp["display_mib"]) if vp.get("display_mib") is not None else (512 if gpu["display"] else 0)
    margin = int(vp["margin_mib"] if vp.get("margin_mib") is not None else 512) + display_mib
    ub = int(_arg_value(args, "-ub") or 1024)

    def fixed_for(v: str) -> int:
        return _AMD_FIXED + (852 + 512 + int((mm_bytes - 629247008) / _MiB) if v == "gpu" else 0)

    def fit(fixed: int, per_tok: int) -> int:
        budget = (gpu["free"] - fixed - margin) * _MiB
        t = math.floor(budget / (per_tok + _AMD_DRAFT_KV + 2 * ub) / 4096) * 4096
        return int(min(max(t, 0), 262144))

    note = ""
    if want == "auto" and vision == "gpu" and fit(fixed_for("gpu"), _AMD_PER_TOKEN["q4_0"]) < _AMD_MIN_WINDOW \
            <= fit(fixed_for("cpu"), _AMD_PER_TOKEN["q4_0"]):
        vision, note = "cpu", "vision encoder moved to the CPU (no room for it on the card)"
    fixed = fixed_for(vision)
    kv = vp.get("kv") or ("q4_0" if fit(fixed, _AMD_PER_TOKEN["q8_0"]) < 131072 else "q8_0")
    if kv not in _AMD_PER_TOKEN:
        raise RuntimeError(f"{s.get('name')}: vram_plan kv must be q8_0 or q4_0 on AMD, not {kv}")
    fit_ctx = fit(fixed, _AMD_PER_TOKEN[kv])
    ctx = min(fit_ctx, int(vp["ctx"])) if vp.get("ctx") else fit_ctx
    return {"engine": "kintsugi-amd", "ctx": ctx, "fit_ctx": fit_ctx, "kv": kv, "cells": ctx, "vision": vision,
            "fixed": fixed, "margin": margin, "ceiling": None, "ok": fit_ctx >= _AMD_MIN_WINDOW, "host_mib": 0,
            "mask_mib": ctx * 2 * ub // _MiB, "ub": ub, "note": note, "gpu": gpu}


def _amd_tune(s: dict[str, Any], bundle: Path, family: str) -> tuple[dict[str, str], str]:
    """Speed switches as Cary's launcher picks them: autotune.txt (written by the bundle's self-test) when it is there,
    else the family's baked set; a variable set in the environment or the launch file wins."""
    vp, env = s["vram_plan"], s.get("env") or {}
    mine = lambda k: bool(os.environ.get(k)) or k in env
    tune_file = bundle / "autotune.txt"
    if vp.get("autotune", True) and tune_file.exists():
        got = {}
        for line in tune_file.read_text(encoding="utf-8", errors="replace").splitlines():
            m = re.match(r"^\s*([A-Z0-9_]+)=(\S*)\s*$", line)
            if m and m.group(1) in _AMD_TUNE_KEYS and not mine(m.group(1)):
                got[m.group(1)] = m.group(2)
        return got, "autotune.txt: " + (" ".join(f"{k}={v}" for k, v in got.items()) or "nothing new")
    if vp.get("baked", True):
        got = {k: v for k, v in _AMD_BAKED.get(family, {}).items() if not mine(k)}
        if got:
            return got, f"baked {family} set: " + " ".join(f"{k}={v}" for k, v in got.items())
    return {}, "off (defaults)"


def _amd_draft(args: list[str], setting: str) -> int:
    """KINTSUGI_DRAFT on the MTP + lookup arguments: auto / mtp = as listed (3), a number = that draft size, 0 / off =
    no drafting. (The DFlash2 drafter is not installed, so auto means MTP, as in Cary's launcher without that file.)"""
    setting = (setting or "auto").lower()
    n = int(_arg_value(args, "--spec-draft-n-max") or 0) if "--spec-type" in args else 0
    if setting.isdigit():
        n = int(setting)
    elif setting == "off":
        n = 0
    if n > 0:
        _set_arg(args, "--spec-draft-n-max", str(n))
        _set_arg(args, "--spec-draft-n-max-tail", str(max(4, n)))
    else:
        for flag in _AMD_SPEC_FLAGS:
            if flag in args:
                i = args.index(flag); del args[i:i + 2]
    return n


def _apply_vram_plan_amd(s: dict[str, Any], gpu: dict[str, Any]) -> dict[str, Any]:
    a, env = s["args"], s["env"]
    bundle = Path(s["binary"]).parent.parent
    tune, tune_txt = _amd_tune(s, bundle, gpu.get("family", ""))
    # KINTSUGI_UB and KINTSUGI_DRAFT are launcher settings, not engine variables: they change the arguments
    ub = tune.pop("KINTSUGI_UB", None) or os.environ.get("KINTSUGI_UB")
    if ub:
        _set_arg(a, "-ub", str(int(ub)))
    draft = _amd_draft(a, tune.pop("KINTSUGI_DRAFT", None) or os.environ.get("KINTSUGI_DRAFT") or "auto")
    p = plan_vram_amd(s, gpu)
    if not p["ok"]:
        raise RuntimeError(
            f"{s.get('name')}: only {p['fit_ctx']} tokens of chat memory fit in the {gpu['free']} MiB free on "
            f"{gpu['name']} (on AMD the whole chat stays on the card; 16,384 tokens at least). Close games, browsers "
            f"with hardware acceleration or other AI apps (LM Studio, Ollama) and send the message again.")
    _set_arg(a, "--device", gpu["engine_dev"])
    _set_arg(a, "-c", str(p["ctx"]))
    _set_arg(a, "-ctk", p["kv"]); _set_arg(a, "-ctv", p["kv"])
    if p["vision"] == "off":
        for flag in ("--mmproj", "--image-max-tokens"):
            if flag in a:
                i = a.index(flag); del a[i:i + 2]
    elif p["vision"] == "cpu":
        _set_arg(a, "--no-mmproj-offload")
    env.update(tune)
    if gpu.get("hip_visible") is not None:
        env["HIP_VISIBLE_DEVICES"] = gpu["hip_visible"]
    if draft > 0:
        env["LLAMA_RS_REPLAY"] = "1"; env["GGML_CUDA_SHARED_POOL"] = "1"
        if not os.environ.get("LLAMA_MTP_DRAFT_UBATCH"):
            env.setdefault("LLAMA_MTP_DRAFT_UBATCH", "256")
    for k, v in (("GGML_CUDA_POOL_RESERVE_MIB", "96"), ("GGML_ESCHA_PREFILL", "recon")):
        if not os.environ.get(k):
            env.setdefault(k, v)
    linux = gpu.get("os") == "linux"
    ckpt = _amd_checkpoints(a, env) if linux else ""
    use = (f"all programs use {gpu['used_system'] if gpu.get('used_system') is not None else '?'}" if linux
           else f"Windows use {gpu['used_windows']}")
    note = (f"vram plan: kintsugi-amd (EXPERIMENTAL{', Linux' if linux else ''}) on {gpu['dev']} {gpu['name']} "
            f"({gpu['arch']}, {gpu['family']}), "
            f"{gpu['total']} MiB, {gpu['free']} free (engine free {gpu['engine_free']}, {use}): "
            f"window {p['ctx']} {p['kv']}, all in VRAM (fits {p['fit_ctx']}), vision on {p['vision'].upper()}, "
            f"fixed {p['fixed']} MiB, margin {p['margin']} MiB, draft {draft}; tune {tune_txt}"
            + (f"; HIP_VISIBLE_DEVICES={gpu['hip_visible']}" if gpu.get("hip_visible") is not None else "")
            + (f"; {p['note']}" if p["note"] else "") + (f"; {ckpt}" if ckpt else ""))
    if s["vram_plan"].get("ctx") and p["fit_ctx"] < int(s["vram_plan"]["ctx"]):
        note += (f"; WARNING the window is smaller than Hermes expects ({s['vram_plan']['ctx']}): close other programs "
                 f"that use the card")
    s["_plan_note"] = note
    s["_plan"] = p
    logger.info(note)
    return s


def _peek(provider: str) -> dict[str, Any]:
    """Settings for registration; falls back to safe defaults if the launch file is missing."""
    try:
        return _settings(provider)
    except Exception:
        engine, uncensored = provider.split("-")[0], MODELS[provider][3]
        return {"port": 18093 if engine == "mirai" else 18094,
                "model_alias": f"{engine}-{'uncensored-' if uncensored else ''}vision"}


def _api_key(s: dict[str, Any]) -> str:
    """Shared server key. The profile's .env must hold the same value (MIRAI_LOCAL_API_KEY)."""
    path = Path(s.get("api_key_file") or STATE / "api-key.txt")
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(secrets.token_hex(24), encoding="utf-8")
    return path.read_text(encoding="utf-8").strip()


def engine_port(s: dict[str, Any]) -> int:
    """The port llama-server listens on. Hermes talks to "port", where the child-safety guard listens (guard.py); the
    guard passes requests on to this one. Default: port + 2 (the installer writes it)."""
    return int(s.get("engine_port") or int(s["port"]) + 2)


def _pid_file(s: dict[str, Any]) -> Path:
    return STATE / f"{s.get('name', 'server')}.pid"


def _variant_file(s: dict[str, Any]) -> Path:
    return STATE / f"{s.get('name', 'server')}.variant"


def _running_variant(s: dict[str, Any]) -> str:
    """Which entry the running server was started for. No file = started by plugin 2.x, which always had the vector."""
    try:
        return _variant_file(s).read_text(encoding="utf-8").strip() or "uncensored"
    except Exception:
        return "uncensored"


# ── processes ───────────────────────────────────────────────────────────────

def _health(host: str, port: int, timeout: float = 2.0) -> int | None:
    """HTTP status of GET /health, or None when nothing answers on the port."""
    try:
        with urllib.request.urlopen(f"http://{host}:{port}/health", timeout=timeout) as r:
            return r.status
    except urllib.error.HTTPError as e:      # 503 = still loading the model
        return e.code
    except Exception:
        return None


def _is_llama_server(pid: int) -> bool:
    if not _IS_WIN:         # Linux: the process name the kernel keeps
        try:
            return Path(f"/proc/{pid}/comm").read_text().strip() == "llama-server"
        except OSError:
            return False
    try:
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"], capture_output=True,
                             text=True, timeout=10, creationflags=_NO_WINDOW).stdout.lower()
        return "llama-server.exe" in out
    except Exception:
        return False


def _listening_pid_linux(port: int, proc: Path = Path("/proc")) -> int | None:
    """The process listening on a TCP port: its socket in /proc/net/tcp(6) (state 0A = LISTEN), then the process that
    holds that socket (/proc/<pid>/fd). Only this user's processes can be read, which is all we stop."""
    inodes = set()
    for name in ("tcp", "tcp6"):
        try:
            lines = (proc / "net" / name).read_text().splitlines()[1:]
        except OSError:
            continue
        for line in lines:
            f = line.split()
            try:
                if len(f) > 9 and f[3] == "0A" and int(f[1].rsplit(":", 1)[1], 16) == port:
                    inodes.add(f"socket:[{f[9]}]")
            except ValueError:
                pass
    if not inodes:
        return None
    try:
        pids = [d for d in proc.iterdir() if d.name.isdigit()]
    except OSError:
        return None
    for d in pids:
        try:
            for fd in (d / "fd").iterdir():
                try:
                    if os.readlink(fd) in inodes:
                        return int(d.name)
                except OSError:
                    pass
        except OSError:
            pass
    return None


def _listening_pid(port: int) -> int | None:
    if not _IS_WIN:
        return _listening_pid_linux(port)
    try:
        out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True, timeout=15,
                             creationflags=_NO_WINDOW).stdout
    except Exception:
        return None
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 5 and parts[0] == "TCP" and parts[1].endswith(f":{port}") and parts[3] == "LISTENING":
            try:
                return int(parts[4])
            except ValueError:
                return None
    return None


_STOP_GRACE_S = 10      # Linux: seconds a stopped server gets to exit by itself before it is killed


def _gone(pid: int, proc: Path = Path("/proc")) -> bool:
    """Linux: True once the process has exited. An exited process not yet collected (a zombie) holds no VRAM and
    counts as gone; when this Hermes process started it, it is collected here so it leaves the process list."""
    try:
        os.waitpid(pid, os.WNOHANG)
    except (ChildProcessError, OSError, AttributeError):
        pass
    try:
        stat = (proc / str(pid) / "stat").read_text()
    except OSError:
        return True
    return stat.rsplit(")", 1)[-1].split()[0] in ("Z", "X")


def _wait_gone(pids: list[int], seconds: float) -> bool:
    deadline = time.monotonic() + seconds
    while True:
        if all(_gone(p) for p in pids):
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.25)


def _ours_linux(pid: int, port: int, proc: Path = Path("/proc")) -> bool:
    """Linux: a llama-server started for this port (its command line has --port <port>), even after it closed the
    port. Used to find a server that hangs while shutting down, which no longer answers on its port."""
    try:
        if (proc / str(pid) / "comm").read_text().strip() != "llama-server":
            return False
        args = (proc / str(pid) / "cmdline").read_bytes().split(b"\0")
    except OSError:
        return False
    return any(a == b"--port" and b == str(port).encode() for a, b in zip(args, args[1:]))


def _stop_server(s: dict[str, Any]) -> None:
    """Stop this model's llama-server (ours only), and wait until its port is free (on Linux: until it has exited)."""
    host, port = s.get("host", "127.0.0.1"), engine_port(s)
    try:
        pid_file = int(_pid_file(s).read_text(encoding="utf-8").strip())
    except Exception:
        pid_file = None
    if _health(host, port) is None:
        # Nothing answers. On Linux a server can still be there, hanging in the ROCm shutdown with its VRAM: stop it.
        if _IS_WIN or pid_file is None or not _ours_linux(pid_file, port) or _gone(pid_file):
            return
    candidates = [pid_file] if pid_file is not None else []
    lp = _listening_pid(port)
    if lp:
        candidates.append(lp)
    ours = [pid for pid in dict.fromkeys(candidates) if _is_llama_server(pid)]
    for pid in ours:
        logger.info("stopping %s server pid=%s to free the GPU", s.get("name"), pid)
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    if not _IS_WIN and ours:
        # SIGTERM only asks. On AMD, llama-server can hang in the ROCm shutdown after it closed its port, still holding
        # its VRAM, so the next server would start on a fuller card (found by Lazm on an RX 7900 XTX). Wait for the
        # process itself, then force it, as Cary's stop.sh does. (On Windows, os.kill already ends it at once.)
        if not _wait_gone(ours, _STOP_GRACE_S):
            for pid in ours:
                if not _gone(pid) and _is_llama_server(pid):
                    logger.warning("%s server pid=%s still running %s s after SIGTERM: killing it", s.get("name"),
                                   pid, _STOP_GRACE_S)
                    try:
                        os.kill(pid, getattr(signal, "SIGKILL", 9))
                    except OSError:
                        pass
            if not _wait_gone(ours, 10):
                logger.warning("%s server did not exit after SIGKILL; its VRAM may still be in use", s.get("name"))
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline and _health(host, port, timeout=1.0) is not None:
        time.sleep(0.5)


def _wait_ready(s: dict[str, Any], timeout_s: float, proc: subprocess.Popen | None) -> None:
    host, port = s.get("host", "127.0.0.1"), engine_port(s)
    log = s.get("log_file", "")
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if proc is not None and proc.poll() is not None:
            raise RuntimeError(
                f"{s.get('name')} server exited during startup (code {proc.returncode}). See {log}. Common causes: "
                f"another model is using the GPU (Hermes Local Models, LM Studio, the workbench), or a file is missing.")
        if _health(host, port) == 200:
            return
        time.sleep(1.0)
    raise TimeoutError(f"{s.get('name')} server not ready after {int(timeout_s)} s; see {log}")


def _spawn(s: dict[str, Any]) -> subprocess.Popen:
    exe = s["binary"]
    if not Path(exe).exists():
        raise FileNotFoundError(f"engine not found: {exe}")
    host, port = s.get("host", "127.0.0.1"), engine_port(s)
    _api_key(s)  # creates the key file on first use
    # The key is passed as a file, so it never appears in the process list.
    cmd = [exe, *s["args"],
           "--host", host, "--port", str(port),
           "--alias", s["model_alias"],
           "--api-key-file", str(Path(s.get("api_key_file") or STATE / "api-key.txt")),
           "--sleep-idle-seconds", str(int(s.get("sleep_idle_seconds", 900)))]
    env = dict(os.environ)
    env.update({k: str(v) for k, v in (s.get("env") or {}).items()})
    env["PATH"] = str(Path(exe).parent) + os.pathsep + env.get("PATH", "")
    if not _IS_WIN:         # Linux: the engine's libraries (and the ROCm runtime of Cary's AMD bundle) are beside it
        env["LD_LIBRARY_PATH"] = str(Path(exe).parent) + (os.pathsep + env["LD_LIBRARY_PATH"] if env.get("LD_LIBRARY_PATH") else "")
    log_path = Path(s.get("log_file") or ROOT / "logs" / f"{s.get('name')}-server.log")
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log = open(log_path, "a", encoding="utf-8", errors="replace")
    log.write(f"\n=== {time.strftime('%Y-%m-%d %H:%M:%S')} start (pid of Hermes {os.getpid()}): {cmd}\n")
    if s.get("_plan_note"):
        log.write(s["_plan_note"] + "\n")
    log.flush()
    flags = 0
    if os.name == "nt":
        # No window, and not tied to the Hermes process that started it (it keeps running, asleep when idle).
        flags = _NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP | 0x01000000  # BREAKAWAY_FROM_JOB
    kw = dict(cwd=str(Path(exe).parent), env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
              close_fds=True)
    if not _IS_WIN:
        kw["start_new_session"] = True      # Linux: its own session (setsid), so it outlives the Hermes process
    try:
        proc = subprocess.Popen(cmd, creationflags=flags, **kw)
    except OSError:
        proc = subprocess.Popen(cmd, creationflags=flags & ~0x01000000, **kw)   # job forbids breakaway
    STATE.mkdir(parents=True, exist_ok=True)
    _pid_file(s).write_text(str(proc.pid), encoding="utf-8")
    _variant_file(s).write_text(s.get("_variant", "uncensored"), encoding="utf-8")
    logger.info("%s server started pid=%s port=%s (%s)", s.get("name"), proc.pid, port, s.get("_variant"))
    return proc


# ── child-safety guard ──────────────────────────────────────────────────────
# Hermes never talks to llama-server directly: it talks to guard.py, a small proxy on the model's public port, which
# passes everything on unchanged except sexual content involving minors (see guard.py). One guard process serves both
# models. It is always on: if it can't start, the model can't be reached.
_GUARD_PY = Path(__file__).with_name("guard.py")
_guard_lock = threading.Lock()
_guard_ok = 0.0


def _public_ports() -> list[int]:
    ports = []
    for launch in dict.fromkeys(m[0] for m in MODELS.values()):
        try:
            s = _load(launch)
        except Exception:
            continue
        if not s.get("unsupported"):
            ports.append(int(s["port"]))
    return ports


def _our_server_pids() -> set[int]:
    """The llama-servers this plugin started (their pid files)."""
    pids = set()
    for launch in dict.fromkeys(m[0] for m in MODELS.values()):
        try:
            pids.add(int(_pid_file(_load(launch)).read_text(encoding="utf-8").strip()))
        except Exception:
            pass
    return pids


def _guard_alive(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/guard/health", timeout=2) as r:
            return r.status == 200 and json.loads(r.read()).get("guard") == "on"
    except Exception:
        return False


def _kill(pid: int) -> None:
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        pass


def ensure_guard() -> None:
    """Start the guard if it isn't answering on every public port; return when it does."""
    global _guard_ok
    if time.monotonic() - _guard_ok < _ALIVE_CACHE_S:
        return
    ports = _public_ports()
    if not ports:
        return
    with _guard_lock:
        if all(_guard_alive(p) for p in ports):
            _guard_ok = time.monotonic()
            return
        STATE.mkdir(parents=True, exist_ok=True)
        lock_file = STATE / "guard-start.lock"
        if lock_file.exists() and time.time() - lock_file.stat().st_mtime < 30:   # another Hermes process starts it
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline and not all(_guard_alive(p) for p in ports):
                time.sleep(0.5)
        if not all(_guard_alive(p) for p in ports):
            lock_file.write_text(str(os.getpid()), encoding="utf-8")
            try:
                pid_file = STATE / "guard.pid"
                try:
                    old = int(pid_file.read_text(encoding="utf-8").strip())
                except Exception:
                    old = None
                ours = {old} | _our_server_pids()
                for p in ports:
                    lp = _listening_pid(p)
                    # an older guard (serving other ports), or a llama-server this plugin started (plugin 3.0 ran it
                    # on the public port). Never anyone else's server, whatever it is.
                    if lp and lp in ours:
                        logger.info("freeing port %s (pid %s) for the child-safety guard", p, lp)
                        _kill(lp)
                deadline = time.monotonic() + 15
                while time.monotonic() < deadline and any(_listening_pid(p) for p in ports):
                    time.sleep(0.25)
                log_path = ROOT / "logs" / "guard-process.log"
                log_path.parent.mkdir(parents=True, exist_ok=True)
                log = open(log_path, "a", encoding="utf-8", errors="replace")
                flags = (_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP | 0x01000000) if _IS_WIN else 0
                kw = dict(cwd=str(ROOT), stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, close_fds=True)
                if not _IS_WIN:
                    kw["start_new_session"] = True
                cmd = [sys.executable or "python", str(_GUARD_PY), "--root", str(ROOT)]
                try:
                    proc = subprocess.Popen(cmd, creationflags=flags, **kw)
                except OSError:
                    proc = subprocess.Popen(cmd, creationflags=flags & ~0x01000000, **kw)
                pid_file.write_text(str(proc.pid), encoding="utf-8")
                deadline = time.monotonic() + 30
                while time.monotonic() < deadline and not all(_guard_alive(p) for p in ports):
                    if proc.poll() is not None:
                        break
                    time.sleep(0.25)
            finally:
                lock_file.unlink(missing_ok=True)
        if not all(_guard_alive(p) for p in ports):
            raise RuntimeError("The child-safety guard did not start, so the local model can't be used. See "
                               f"{ROOT / 'logs' / 'guard.log'} and {ROOT / 'logs' / 'guard-process.log'}; running the "
                               "installer again usually fixes it.")
        _guard_ok = time.monotonic()


def ensure_running(provider: str) -> None:
    """Start this provider's server if needed (stopping the other local model first, or restarting this model's
    server when it runs for the other entry, plain vs uncensored); return when it answers."""
    ensure_guard()
    if time.monotonic() - _last_ok[provider] < _ALIVE_CACHE_S:
        return
    launch = MODELS[provider][0]
    s = _settings(provider)
    if s.get("unsupported"):            # e.g. Mirai on an AMD card: the installer writes why
        raise RuntimeError(f"{MODELS[provider][1]}: {s['unsupported']}")
    host, port = s.get("host", "127.0.0.1"), engine_port(s)
    timeout_s = float(s.get("startup_timeout_s", 300))
    if _health(host, port) == 200 and _running_variant(s) == s["_variant"]:
        _last_ok[provider] = time.monotonic()
        return
    with _locks[launch]:
        status = _health(host, port)
        if status is not None and _running_variant(s) != s["_variant"]:
            logger.info("%s server runs %s, %s wanted: restarting it", s.get("name"), _running_variant(s), s["_variant"])
            for p, m in MODELS.items():
                if m[0] == launch:
                    _last_ok[p] = 0.0
            _stop_server(s)
            status = _health(host, port)
        if status is None:
            lock_file = STATE / f"{s.get('name')}-start.lock"
            STATE.mkdir(parents=True, exist_ok=True)
            fresh = lock_file.exists() and time.time() - lock_file.stat().st_mtime < timeout_s
            if fresh:            # another Hermes process (CLI, desktop backend) is starting it
                _wait_ready(s, timeout_s, None)
                if _running_variant(s) != s["_variant"]:      # it was starting the other entry: start ours
                    _stop_server(s)
                    fresh = False
            if not fresh:
                lock_file.write_text(str(os.getpid()), encoding="utf-8")
                try:
                    _stop_server(s)     # Linux: a server of this model still hanging in its shutdown (no-op otherwise)
                    for other in dict.fromkeys(m[0] for m in MODELS.values()):
                        if other != launch:
                            try:
                                _stop_server(_load(other))
                            except Exception as e:  # a missing launch file must not block this model
                                logger.warning("could not stop %s: %s", other, e)
                    for p in MODELS:
                        if p != provider:
                            _last_ok[p] = 0.0
                    _wait_ready(s, timeout_s, _spawn(_apply_vram_plan(s)))
                finally:
                    lock_file.unlink(missing_ok=True)
        elif status != 200:      # loading (503), for this entry (checked above)
            _wait_ready(s, timeout_s, None)
        _last_ok[provider] = time.monotonic()


# ── provider profiles ───────────────────────────────────────────────────────

class LocalModelProfile(ProviderProfile):
    """OpenAI-compatible local endpoint that is started on demand."""

    def fetch_models(self, *, api_key=None, base_url=None, timeout=8.0):
        # Never start a 20 GB model just to fill a picker.
        return list(self.fallback_models)

    def build_api_kwargs_extras(self, *, reasoning_config=None, **context):
        # Runs for every request Hermes builds for this provider (main chat and side tasks).
        ensure_running(self.name)
        effort, enabled = "medium", True
        if isinstance(reasoning_config, dict):
            enabled = reasoning_config.get("enabled", True) is not False
            e = str(reasoning_config.get("effort") or "medium").lower()
            if e in ("none", "off"):
                enabled = False
            effort = "low" if e in ("minimal", "low") else "medium"
        extra_body: dict[str, Any] = {}
        if not enabled:
            extra_body["chat_template_kwargs"] = {"enable_thinking": False}
        return extra_body, {"reasoning_effort": effort}


for _name, (_launch, _display, _desc, _unc) in (MODELS.items() if register_provider else ()):
    _s = _peek(_name)
    if _s.get("unsupported"):           # not offered in the picker on this PC (Mirai on AMD cards)
        continue
    _model = _s["model_alias"]
    register_provider(LocalModelProfile(
        name=_name,
        aliases=(_name.split("-")[0],) if _unc else (),     # "mirai" / "kintsugi" keep meaning what they did in 2.x
        display_name=_display,
        description=_desc,
        env_vars=("MIRAI_LOCAL_API_KEY",),
        base_url=f"http://127.0.0.1:{int(_s['port'])}/v1",
        auth_type="api_key",
        supports_vision=True,
        supports_model_listing=False,
        supports_health_check=False,
        fallback_models=(_model,),
        model_capabilities={
            _model: {
                "supports_vision": True,
                "supports_tools": True,
                "supports_reasoning": True,
                "context_window": _ctx(_s) if "args" in _s else 262144,
                "model_family": "qwen",
            },
        },
    ))
