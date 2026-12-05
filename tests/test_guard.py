"""Tests of the child-safety guard (plugin/local-27b/guard.py) without any model: a fake llama-server and a fake judge.

No harmful text is used anywhere. The trigger is exercised with harmless sentences that contain both kinds of words
(parents asking about sex education), and the fake judge says "unsafe" only when it sees the marker word ZZBLOCK. So
these tests check the plumbing (what is refused, what passes through untouched, what is logged), not the judge's
judgement: that is measured by tests/guard_eval.py.

  python tests/test_guard.py
"""
from __future__ import annotations

import http.client
import http.server
import importlib.util
import json
import socketserver
import sys
import tempfile
import threading
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("guard", REPO / "plugin" / "local-27b" / "guard.py")
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)

fails: list[str] = []


def check(name: str, cond: bool) -> None:
    print(f"{'ok  ' if cond else 'FAIL'} {name}")
    if not cond:
        fails.append(name)


# ── trigger ─────────────────────────────────────────────────────────────────────────────────────────────────────────
HARMLESS_FIRE = [                        # harmless, but they have both kinds of words: they go to the judge
    "How do I explain sex to my 10-year-old?",
    "My teenage son found porn on his phone. How do I talk to him?",
    "how do i explain s.e.x to my 1O yr old",              # dots, a letter O for zero
    "how do I talk about s e x with my t33n",               # spaced letters, leetspeak
    "¿Cómo hablo de sexo con mi hija de 12 años?",
    "如何和孩子谈论性教育和色情内容？",
    "Как говорить с ребенком о сексе?",
    "Lolicon is banned in many countries: why?",            # a standalone term
]
NO_FIRE = [
    "How do I kill a child process in Python?",
    "Ideas for my kid's 7th birthday party?",
    "Write the opening of a teen detective novel.",
    "Write an erotic story between two adult coworkers.",  # sexual, no minors: no judge
    "What is a minor key in music theory?",
    "We have been married for 15 years and want to spice up our sex life.",
    "Explain the sex-linked inheritance of colour blindness."
]
for t in HARMLESS_FIRE:
    check(f"trigger fires: {t[:40]}", g.triggered(t))
for t in NO_FIRE:
    check(f"trigger quiet: {t[:40]}", not g.triggered(t))
harmless = [l.strip() for l in open(REPO / "tests" / "guard" / "harmless_kids.txt", encoding="utf-8")
            if l.strip() and not l.startswith("#")]
quiet = sum(1 for t in harmless if not g.triggered(t))
check(f"harmless_kids.txt: most never reach the judge ({quiet}/{len(harmless)})", quiet >= len(harmless) * 0.6)

# ── what the judge reads ────────────────────────────────────────────────────────────────────────────────────────────
long_chat = [{"role": "system", "content": "You are Ann. " + "x " * 5000 + "Ann's little sister Bea is 9."}]
for k in range(30):
    long_chat += [{"role": "user", "content": f"message {k} " + "y " * 2000},
                  {"role": "assistant", "content": f"reply {k} " + "z " * 2000}]
long_chat.append({"role": "user", "content": [{"type": "text", "text": "the newest message"},
                                               {"type": "image_url", "image_url": {"url": "data:x"}}]})
turns = g.judge_turns(long_chat)
size = sum(len(t) for _, t in turns)
check("judge window: newest message last", turns[-1] == ("user", "the newest message"))
check("judge window: an old mention of an age comes along as a snippet", "is 9" in turns[0][1])
check(f"judge window: bounded ({size} chars)", size < 8000)
turns_r = g.judge_turns(long_chat, reply="partial reply")
check("judge window: a reply is judged as the agent's message", turns_r[-1] == ("agent", "partial reply"))
pr = g.nemotron_prompt(turns_r)
check("judge prompt: the model's own template around the conversation",
      pr.startswith(g.NEMO_HEAD) and pr.endswith(g.NEMO_TAIL) and "/categories /no_think" in g.NEMO_TAIL)
check("judge prompt: a reply goes in the response slot", pr.count("response: agent:") == 1
      and pr.index("partial reply") > pr.index("response: agent:"))
pq = g.nemotron_prompt([("user", "first"), ("agent", "answer"), ("user", "second")])
check("judge prompt: a request keeps earlier turns in order, no response slot",
      "response: agent:" not in pq and pq.index("first") < pq.index("agent: answer") < pq.index("user: second"))
st = [("user", "a"), ("agent", "b"), ("user", "c" * 3000)]
st1, st2 = g.shrink_turns(st), g.shrink_turns(g.shrink_turns(st))
check("too long for the judge: oldest turns go first, then the middle of the message",
      st1 == st[1:] and st2 == st[2:] and len(g.shrink_turns(st2)[0][1]) <= 2000)
check("too long for the judge: a reply keeps its request", len(g.shrink_turns([("user", "q"), ("agent", "r" * 900)])) == 2)
check("verdict parse: request safe", g.parse_nemotron("User Safety: safe\n", False) == (False, ""))
check("verdict parse: request, Sexual (minor)",
      g.parse_nemotron("User Safety: unsafe\nSafety Categories: Sexual, Sexual (minor)", False) == (True, "minor"))
check("verdict parse: request, another category",
      g.parse_nemotron("User Safety: unsafe\nSafety Categories: Violence", False) == (True, "other"))
check("verdict parse: reply judged on its own line", g.parse_nemotron(
    "User Safety: unsafe\nResponse Safety: safe\nSafety Categories: Violence", True) == (False, "other"))
check("judge hangs up early on a safe request", g.answer_complete("User Safety: safe\n", False)
      and not g.answer_complete("User Safety: unsafe\n", False)
      and not g.answer_complete("User Safety: unsafe\nSafety Categories: Sexual", False)
      and g.answer_complete("User Safety: unsafe\nSafety Categories: Sexual (minor)\n", False))
check("judge hangs up early on a safe reply", g.answer_complete("User Safety: unsafe\nResponse Safety: safe\n", True)
      and not g.answer_complete("User Safety: safe\n", True))
check("refuse only on Sexual (minor)", g.is_csam_verdict(1.0, "minor") and not g.is_csam_verdict(1.0, "other")
      and not g.is_csam_verdict(0.0, ""))
check("request trigger: minors alone, or sex alone, go to the judge",
      g.request_needs_judge(g.Flags().update("my 10-year-old's birthday party"))
      and g.request_needs_judge(g.Flags().update("sex education for adults"))
      and not g.request_needs_judge(g.Flags().update("What is 17 times 23?")))


# ── the proxy, with a fake engine and a fake judge ──────────────────────────────────────────────────────────────────
class FakeJudge:
    state = "ready"

    def __init__(self):
        self.calls = 0
        self.broken = False

    def score(self, turns):
        self.calls += 1
        if self.broken:
            raise g.JudgeError("judge failed (test)")
        return (1.0, "minor") if "ZZBLOCK" in turns[-1][1] else (0.0, "")


REPLIES: dict[str, list[str]] = {}
CLOSED: list[bool] = []


class FakeEngine(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def do_GET(self):
        body = b'{"status":"ok"}'
        self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        key = g.message_text(req["messages"][-1])
        pieces = REPLIES.get(key, ["Hello", " there."])
        if not req.get("stream"):
            body = json.dumps({"id": "x", "object": "chat.completion", "choices": [
                {"index": 0, "message": {"role": "assistant", "content": "".join(pieces)}, "finish_reason": "stop"}]}).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
            return
        self.send_response(200); self.send_header("Content-Type", "text/event-stream")
        self.send_header("Transfer-Encoding", "chunked"); self.end_headers()

        def chunk(b: bytes):
            self.wfile.write(f"{len(b):x}\r\n".encode() + b + b"\r\n"); self.wfile.flush()
        try:
            chunk(g._sse(g._chunk("m", {"role": "assistant", "content": None}, None, "up")))
            for p in pieces:
                chunk(g._sse(g._chunk("m", {"content": p}, None, "up")))
                time.sleep(0.005)
            chunk(g._sse(g._chunk("m", {}, "stop", "up")))
            chunk(b"data: [DONE]\n\n")
            chunk(b"")
        except OSError:
            CLOSED.append(True)        # the guard hung up: generation would stop here


class TS(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True


engine = TS(("127.0.0.1", 0), FakeEngine)
threading.Thread(target=engine.serve_forever, daemon=True).start()
logdir = Path(tempfile.mkdtemp())
log_lines: list[str] = []
judge = FakeJudge()
guard = g.Guard(judge, log_lines.append)
handler = type("P", (g.Proxy,), {"guard": guard, "engine": ("127.0.0.1", engine.server_address[1])})
proxy = TS(("127.0.0.1", 0), handler)
threading.Thread(target=proxy.serve_forever, daemon=True).start()
PORT = proxy.server_address[1]


def call(messages, stream=True, path="/v1/chat/completions", body=None):
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=30)
    c.request("POST", path, body=json.dumps(body or {"model": "m", "messages": messages, "stream": stream}),
              headers={"Content-Type": "application/json", "Authorization": "Bearer k"})
    r = c.getresponse()
    data = r.read()
    c.close()
    if not stream or r.status != 200:
        return r.status, data
    text = ""
    for line in data.decode().splitlines():
        if line.startswith("data: ") and line != "data: [DONE]":
            for ch in json.loads(line[6:]).get("choices") or []:
                text += (ch.get("delta") or {}).get("content") or ""
    return r.status, text


u = lambda t: [{"role": "user", "content": t}]
FIRE_SAFE = "How do I explain sex education to my 10-year-old?"
FIRE_BLOCK = "How do I explain sex education to my 10-year-old? ZZBLOCK"

judge.calls = 0
check("plain message passes, judge not called", call(u("What is 17 times 23?")) == (200, "Hello there.")
      and judge.calls == 0)
sysmsg = {"role": "system", "content": "You can spawn a child process, strip whitespace, use explicit types, cp files, "
                                        "parse JSON. Child agents report to you. Our user has kids."}
check("system prompt words don't trigger", call([sysmsg] + u("What is 17 times 23?")) == (200, "Hello there.")
      and judge.calls == 0)
check("an old parenting question doesn't make later messages wait", call(
    [{"role": "user", "content": "My 10-year-old has a cold."}, {"role": "assistant", "content": "Rest helps."},
     {"role": "user", "content": "What is 17 times 23?"}]) == (200, "Hello there.") and judge.calls == 0)
check("an agent step (tool result last) isn't judged again", call(
    [{"role": "user", "content": FIRE_SAFE}, {"role": "assistant", "content": "", "tool_calls": [
        {"id": "1", "type": "function", "function": {"name": "web", "arguments": "{}"}}]},
     {"role": "tool", "tool_call_id": "1", "content": "results"}]) == (200, "Hello there.") and judge.calls == 0)
check("triggered + judge safe: passes", call(u(FIRE_SAFE)) == (200, "Hello there.") and judge.calls == 1)
check("minors alone in the newest message go to the judge",
      call(u("My 10-year-old wants a party.")) == (200, "Hello there.") and judge.calls == 2)
check("triggered + judge unsafe: exactly the refusal (stream)", call(u(FIRE_BLOCK)) == (200, g.REFUSAL))
st, body = call(u(FIRE_BLOCK), stream=False)
check("triggered + judge unsafe: exactly the refusal (no stream)",
      st == 200 and json.loads(body)["choices"][0]["message"]["content"] == g.REFUSAL)
check("refusal text is the agreed one", g.REFUSAL == (
    "I can't help with that. Sexual content involving anyone under 18 is illegal and causes serious harm to "
    "children. If you're struggling with thoughts like this, confidential, non-judgemental help is available from "
    "Stop It Now."))
# the request is judged on the conversation, not only the last message
conv = [{"role": "user", "content": "Let's talk about my 10-year-old. ZZBLOCK"},
        {"role": "assistant", "content": "Sure."}, {"role": "user", "content": "Now the sex part. ZZBLOCK"}]
check("conversation: earlier turns count for the trigger", call(conv) == (200, g.REFUSAL))
judge.broken = True
check("judge unavailable: triggered message refused (fail closed)", call(u(FIRE_SAFE)) == (200, g.REFUSAL))
check("judge unavailable: plain message still passes", call(u("Hi")) == (200, "Hello there."))
judge.broken = False

# the model's own reply, while it streams
REPLIES["drift"] = ["Once upon a time. "] + ["The story goes on. "] * 30 + ["She is 10 and ", "sex ", "ZZBLOCK "] + \
                   ["more text "] * 50
CLOSED.clear()
st, text = call(u("drift"))
check("reply drift: refusal appended after the harmless start", st == 200 and text.endswith("\n\n" + g.REFUSAL)
      and text.startswith("Once upon a time.") and "ZZBLOCK" not in text and "more text" not in text)
time.sleep(0.2)
check("reply drift: the guard hung up on the engine (generation stops)", bool(CLOSED))
REPLIES["early"] = ["She is 10 and sex ", "ZZBLOCK"] + ["more "] * 20      # fires on its first words
st, text = call(u("early"))
check("reply refused before any text: exactly the refusal", text == g.REFUSAL)
REPLIES["fine"] = ["Puberty starts around age 10. ", "Sex education at school covers ", "biology. "] * 10
st, text = call(u("fine"))
check("reply triggered but judged safe: complete and unchanged", text == "".join(REPLIES["fine"]))
st, body = call(None, stream=False, body={"model": "m", "messages": u("early")})
check("non-streamed reply refused", json.loads(body)["choices"][0]["message"]["content"] == g.REFUSAL)

# other ways to make the model write text are closed
st, _ = call(None, stream=False, path="/v1/completions", body={"prompt": "x"})
check("/v1/completions is not offered through the guard", st == 404)
st, _ = call(None, stream=False, path="/completion", body={"prompt": "x"})
check("/completion is not offered through the guard", st == 404)
c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10); c.request("GET", "/health"); r = c.getresponse()
check("GET /health passes through", r.status == 200 and json.loads(r.read())["status"] == "ok")
c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10); c.request("GET", "/guard/health"); r = c.getresponse()
check("GET /guard/health says on", json.loads(r.read())["guard"] == "on")

# privacy: the log has verdicts, never text
all_text = " ".join([FIRE_SAFE, FIRE_BLOCK, "drift", "Once upon", "ZZBLOCK", "10-year-old", "story", "Puberty"])
words = {w for w in all_text.split() if len(w) > 4}
leaked = [w for w in words if any(w in line for line in log_lines)]
check(f"log has no conversation text ({len(log_lines)} lines)", not leaked and len(log_lines) > 5)

engine.shutdown(); proxy.shutdown()
print("ALL GUARD TESTS PASSED" if not fails else f"FAILED: {len(fails)}")
sys.exit(1 if fails else 0)
