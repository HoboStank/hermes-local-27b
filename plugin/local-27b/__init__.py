"""Local 27B models for Hermes — a model-provider plugin that runs uncensored Qwen3.8-27B builds on this PC on demand.

Two entries in the Hermes model picker (both uncensored with alesha-pro's refusal-direction vector, both with vision
and a 262,144-token context):
  * "Mirai (local)"     provider mirai-local     model mirai-uncensored-vision     engine: Cary Palmer's mirai-s-ada (built here)
  * "Kintsugi (local)"  provider kintsugi-local  model kintsugi-uncensored-vision  engine: Cary Palmer's Kintsugi-27B bundle

How it works
  * Before every request Hermes builds for one of these providers, the plugin makes sure that model's server is
    running (started hidden, no window, from <name>-launch.json) and waits until it answers.
  * Only one of the two may be on the GPU (each needs ~20 GB of the 32 GB card): starting one first stops the other
    model's server. The stopped one starts again by itself the next time it is used.
  * Smaller cards (12-24 GB): a launch file with a "vram_plan" block is sized to the card each time the server
    starts, with the formulas of Cary Palmer's own launchers (mirai-s-ada start-server.ps1, Kintsugi-27B v1.2.5
    start-server.ps1): the first part of the context stays in VRAM, the rest in system RAM (tiered K/V cache).
  * Idle handling is the engine's own: after `sleep_idle_seconds` without requests a server unloads its model and frees
    GPU memory; the next request reloads it automatically.

Folder: see _find_root()  — launch files, logs\\, state\\ (key, PIDs, locks).
Standard library only. Nothing here touches the local-model-workbench.
"""

from __future__ import annotations

import json
import logging
import os
import secrets
import signal
import subprocess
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

# provider name -> (launch file, display name, picker description)
MODELS: dict[str, tuple[str, str, str]] = {
    "mirai-local": ("mirai-launch.json", "Mirai (local)",
                    "Mirai S 27B on this PC: uncensored, vision, 262K context. Starts on first message."),
    "kintsugi-local": ("kintsugi-launch.json", "Kintsugi (local)",
                       "Kintsugi 27B on this PC: uncensored, vision, 262K context. Starts on first message."),
}

_locks = {name: threading.Lock() for name in MODELS}
_last_ok: dict[str, float] = {name: 0.0 for name in MODELS}
_ALIVE_CACHE_S = 5.0
_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


# ── settings ────────────────────────────────────────────────────────────────

def _expand(value: Any) -> Any:
    if isinstance(value, str):
        return value.replace("{root}", str(ROOT)).replace("/", os.sep) if "{root}" in value else value
    if isinstance(value, list):
        return [_expand(v) for v in value]
    if isinstance(value, dict):
        return {k: _expand(v) for k, v in value.items()}
    return value


def _settings(provider: str) -> dict[str, Any]:
    with open(ROOT / MODELS[provider][0], encoding="utf-8") as f:
        return _expand(json.load(f))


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
    if os.name != "nt":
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


def _peek(provider: str) -> dict[str, Any]:
    """Settings for registration; falls back to safe defaults if the launch file is missing."""
    try:
        return _settings(provider)
    except Exception:
        return {"port": 18093 if provider == "mirai-local" else 18094,
                "model_alias": "mirai-uncensored-vision" if provider == "mirai-local" else "kintsugi-uncensored-vision"}


def _api_key(s: dict[str, Any]) -> str:
    """Shared server key. The profile's .env must hold the same value (MIRAI_LOCAL_API_KEY)."""
    path = Path(s.get("api_key_file") or STATE / "api-key.txt")
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(secrets.token_hex(24), encoding="utf-8")
    return path.read_text(encoding="utf-8").strip()


def _pid_file(s: dict[str, Any]) -> Path:
    return STATE / f"{s.get('name', 'server')}.pid"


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
    try:
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"], capture_output=True,
                             text=True, timeout=10, creationflags=_NO_WINDOW).stdout.lower()
        return "llama-server.exe" in out
    except Exception:
        return False


def _listening_pid(port: int) -> int | None:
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


def _stop_server(s: dict[str, Any]) -> None:
    """Stop this model's llama-server (ours only), and wait until its port is free."""
    host, port = s.get("host", "127.0.0.1"), int(s["port"])
    if _health(host, port) is None:
        return
    candidates = []
    try:
        candidates.append(int(_pid_file(s).read_text(encoding="utf-8").strip()))
    except Exception:
        pass
    lp = _listening_pid(port)
    if lp:
        candidates.append(lp)
    for pid in dict.fromkeys(candidates):
        if _is_llama_server(pid):
            logger.info("stopping %s server pid=%s to free the GPU", s.get("name"), pid)
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                pass
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline and _health(host, port, timeout=1.0) is not None:
        time.sleep(0.5)


def _wait_ready(s: dict[str, Any], timeout_s: float, proc: subprocess.Popen | None) -> None:
    host, port = s.get("host", "127.0.0.1"), int(s["port"])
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
    host, port = s.get("host", "127.0.0.1"), int(s["port"])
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
    try:
        proc = subprocess.Popen(cmd, creationflags=flags, **kw)
    except OSError:
        proc = subprocess.Popen(cmd, creationflags=flags & ~0x01000000, **kw)   # job forbids breakaway
    STATE.mkdir(parents=True, exist_ok=True)
    _pid_file(s).write_text(str(proc.pid), encoding="utf-8")
    logger.info("%s server started pid=%s port=%s", s.get("name"), proc.pid, port)
    return proc


def ensure_running(provider: str) -> None:
    """Start this provider's server if needed (stopping the other local model first); return when it answers."""
    if time.monotonic() - _last_ok[provider] < _ALIVE_CACHE_S:
        return
    s = _settings(provider)
    host, port = s.get("host", "127.0.0.1"), int(s["port"])
    timeout_s = float(s.get("startup_timeout_s", 300))
    if _health(host, port) == 200:
        _last_ok[provider] = time.monotonic()
        return
    with _locks[provider]:
        status = _health(host, port)
        if status is None:
            lock_file = STATE / f"{s.get('name')}-start.lock"
            STATE.mkdir(parents=True, exist_ok=True)
            fresh = lock_file.exists() and time.time() - lock_file.stat().st_mtime < timeout_s
            if fresh:            # another Hermes process (CLI, desktop backend) is starting it
                _wait_ready(s, timeout_s, None)
            else:
                lock_file.write_text(str(os.getpid()), encoding="utf-8")
                try:
                    for other in MODELS:
                        if other != provider:
                            try:
                                _stop_server(_settings(other))
                            except Exception as e:  # a missing launch file must not block this model
                                logger.warning("could not stop %s: %s", other, e)
                            _last_ok[other] = 0.0
                    _wait_ready(s, timeout_s, _spawn(_apply_vram_plan(s)))
                finally:
                    lock_file.unlink(missing_ok=True)
        elif status != 200:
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


for _name, (_launch, _display, _desc) in (MODELS.items() if register_provider else ()):
    _s = _peek(_name)
    _model = _s["model_alias"]
    register_provider(LocalModelProfile(
        name=_name,
        aliases=(_name.split("-")[0],),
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
