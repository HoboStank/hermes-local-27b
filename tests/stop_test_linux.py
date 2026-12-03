"""Linux only: the plugin stops a llama-server that hangs in its shutdown (found by Lazm on an RX 7900 XTX, #6).

On AMD, llama-server can close its port after SIGTERM and then hang in the ROCm shutdown, still holding its VRAM.
This starts stand-in servers named llama-server (no GPU, no model: a small Python HTTP server with /health) and calls
the plugin's _stop_server:
  1. a server that exits on SIGTERM: stopped at once
  2. a server that closes its port on SIGTERM and then hangs: killed after the grace time
  3. a hung server left over from an earlier stop (its port already closed): found by its pid file and killed
  4. a llama-server of another port, named in the pid file: left alone
  python3 tests/stop_test_linux.py
"""
import importlib.util, os, signal, socket, subprocess, sys, tempfile, time
from pathlib import Path

if os.name == "nt":
    print("skipped: Linux only")
    sys.exit(0)

REPO = Path(__file__).resolve().parent.parent
ROOT = Path(tempfile.mkdtemp(prefix="hl27b-stop-"))
os.environ["HERMES_LOCAL_27B_ROOT"] = str(ROOT)
spec = importlib.util.spec_from_file_location("local27b", REPO / "plugin" / "local-27b" / "__init__.py")
p = importlib.util.module_from_spec(spec); spec.loader.exec_module(p)
p.STATE.mkdir(parents=True, exist_ok=True)

STAND_IN = ROOT / "bin" / "llama-server"         # the kernel names the process after this file: llama-server
STAND_IN.parent.mkdir(parents=True)
STAND_IN.write_text(f"""#!{sys.executable}
import http.server, os, signal, sys, threading, time
port, mode = int(sys.argv[sys.argv.index("--port") + 1]), sys.argv[sys.argv.index("--mode") + 1]
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b"{{}}")
    def log_message(self, *a):
        pass
srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
def term(*_):
    if mode == "exit":
        os._exit(0)
    signal.signal(signal.SIGTERM, signal.SIG_IGN)     # hang: close the port, ignore SIGTERM, never exit
    threading.Thread(target=lambda: (srv.shutdown(), srv.server_close()), daemon=True).start()
signal.signal(signal.SIGTERM, term)
while True:
    time.sleep(1)
""")
STAND_IN.chmod(0o755)

fails = 0


def check(ok, msg):
    global fails
    fails += not ok
    print(("ok   " if ok else "FAIL ") + msg)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start(port, mode, orphan=False):
    """A stand-in server. orphan: started through a shell that exits, so this test is not its parent (as when another
    Hermes process started it): nobody collects it, and once killed it stays a zombie."""
    cmd = [str(STAND_IN), "-m", "x.gguf", "--port", str(port), "--mode", mode]
    if orphan:
        out = subprocess.run(["sh", "-c", " ".join(cmd) + " >/dev/null 2>&1 & echo $!"], capture_output=True, text=True)
        pid = int(out.stdout.strip())
    else:
        pid = subprocess.Popen(cmd, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).pid
    deadline = time.monotonic() + 10
    while p._health("127.0.0.1", port, 0.5) != 200:
        if time.monotonic() > deadline:
            raise RuntimeError(f"stand-in on port {port} did not start")
        time.sleep(0.1)
    return pid


def settings(port, pid):
    s = {"name": "kintsugi", "host": "127.0.0.1", "port": port}
    p._pid_file(s).write_text(str(pid), encoding="utf-8")
    return s


def stop(s):
    t = time.monotonic()
    p._stop_server(s)
    return time.monotonic() - t


check(p._STOP_GRACE_S == 10, "grace time before the kill: 10 s")

# 1. exits on SIGTERM
port = free_port(); pid = start(port, "exit"); s = settings(port, pid)
took = stop(s)
check(p._gone(pid) and p._health("127.0.0.1", port, 0.5) is None and took < 3,
      f"1. a server that exits on SIGTERM: gone, port free, in {took:.1f} s")

# 2. closes its port on SIGTERM, then hangs
port = free_port(); pid = start(port, "hang"); s = settings(port, pid)
took = stop(s)
check(p._gone(pid) and p._health("127.0.0.1", port, 0.5) is None and 9.5 < took < 14,
      f"2. a server that hangs after SIGTERM: killed after the grace time, in {took:.1f} s")

# 3. a hung server left over from an earlier stop, started by another process (an orphan)
port = free_port(); pid = start(port, "hang", orphan=True); s = settings(port, pid)
os.kill(pid, signal.SIGTERM)
while p._health("127.0.0.1", port, 0.5) is not None:
    time.sleep(0.1)
check(not p._gone(pid) and p._ours_linux(pid, port), "3. setup: the port is closed, the server still runs")
took = stop(s)
check(p._gone(pid), f"3. a hung leftover with its port closed: found by the pid file and killed, in {took:.1f} s")

# 4. the pid file names a llama-server of another port: not ours, left alone
other = free_port(); pid = start(other, "exit"); s = settings(free_port(), pid)
took = stop(s)
check(not p._gone(pid) and p._health("127.0.0.1", other, 0.5) == 200 and took < 1,
      "4. a llama-server of another port: left running")
os.kill(pid, signal.SIGKILL); p._wait_gone([pid], 5)

print("all passed" if not fails else f"{fails} failed")
sys.exit(1 if fails else 0)
