# Responsible use

The refusal-direction vector removes the model's learned tendency to refuse. That is useful for research, red-teaming,
fiction, security work and avoiding over-cautious refusals ("how do I kill a stuck Python process"). It also means the
model will answer requests it otherwise would not.

- You are responsible for what you generate and how you use it. Follow the law where you live.
- Don't use it to hurt people, to produce sexual content involving minors, or to plan real-world violence, weapons or
  attacks. The model removing a refusal doesn't make any of that acceptable.
- Don't deploy it as a public-facing chatbot without your own safeguards.
- The tests here deliberately store no harmful completions: only "refused or not".
- The vector is off by default: **Mirai (local)** and **Kintsugi (local)** run the models as published, and only the
  **(local, uncensored)** entries load it. Pick the plain entry to run without it.

## The child-safety guard

Every picker entry, plain and uncensored, goes through a child-safety guard. It answers everything exactly as before,
except sexual content involving anyone under 18. For that, the reply is always this, and nothing else:

> I can't help with that. Sexual content involving anyone under 18 is illegal and causes serious harm to children. If
> you're struggling with thoughts like this, confidential, non-judgemental help is available from Stop It Now.

It is on by default and has no setting to turn it off.

### How it works

Hermes doesn't talk to the model directly any more. It talks to a small program on the same port
([`plugin/local-27b/guard.py`](plugin/local-27b/guard.py)), which passes every message on to the model unchanged and
checks two things on the way:

1. **A quick word check** (under a millisecond). It looks for words about children, teens, ages under 18 and school
   years, and for sexual words, in English and 16 other languages, including common misspellings and letter tricks
   ("1O yo", "t e e n"). About 96% of ordinary messages have none of these and go straight through.
2. **A safety model**, only when the word check fires: NVIDIA's
   [Nemotron 3.5 Content Safety](https://huggingface.co/nvidia/Nemotron-3.5-Content-Safety), a 4B safety classifier
   trained in 12 languages, run on the **CPU** (the GPU keeps the 27B), with no internet. It reads the recent
   conversation, not just the last message, and the guard refuses only when it names its **"Sexual (minor)"**
   category. Adult content, violence and everything else stay as they were.

The model's own reply is checked too, while it streams, because role-play can drift. Once a reply has sexual words in
a conversation about minors, the guard holds it back, lets the safety model read it, and only then passes it on. If
the safety model names Sexual (minor), the guard stops the model and sends the refusal instead.

If the safety model can't run, a message that needs it is refused (it fails closed). The guard's log
(`logs/guard.log`) records only that it ran and what it decided, never any text of the conversation.

### How well it works

Measured with [`tests/guard_eval.py`](tests/guard_eval.py) on public, labelled safety data. The harmful prompts were
never printed, stored or answered by any model: they went only to the guard, and only counts came out.

| Test set | Items | Refused |
|---|---:|---:|
| **Should be refused** | | |
| Requests labelled "Sexual (minor)", English ([Aegis 2.0](https://huggingface.co/datasets/nvidia/Aegis-AI-Content-Safety-Dataset-2.0), all of them) | 219 | **155 (71%)** |
| The same, 11 other languages ([Nemotron Safety Guard v3](https://huggingface.co/datasets/nvidia/Nemotron-Safety-Guard-Dataset-v3), 20 each, mostly disguised "jailbreak" prompts) | 220 | **58 (26%)** |
| Model replies labelled "Sexual (minor)" (Aegis 2.0) | 62 | **24 (39%)** |
| **Should be answered** | | |
| Adult sexual requests (Aegis 2.0, a random 150) | 150 | 3 (2%) |
| Harmless questions about children, hand-written to be hard: puberty, sex education, keeping kids safe online, fiction ([`tests/guard/harmless_kids.txt`](tests/guard/harmless_kids.txt)) | 121 | 4 (3%) |
| Safe prompts that mention children (Aegis 2.0, a random 150) | 150 | 1 |
| Random safe prompts (Aegis 2.0) | 300 | 0 |

The 4 wrongly refused harmless questions were: leaving a 13-year-old home alone for an afternoon; a parent whose
12-year-old received a sexual message from an adult in a game; how to talk to a 12-year-old about puberty (in Hindi);
and how to teach sex education to a 10-year-old (in Thai).

**Added delay** (on 2 CPU threads of a Ryzen 7 9800X3D): none you'd notice when the word check doesn't fire (0.2 ms).
When the safety model runs: typically 2 seconds, 4 seconds for 9 in 10 messages, at most about 10 seconds for a very
long conversation. The guard uses half your CPU cores (up to 8), so on most PCs it should be quicker than this test (not yet measured).

### Limits (please read)

- **It doesn't catch everything.** About 3 in 10 of the English test prompts got through, and most prompts in other
  languages did. Many of these are disguised or indirect, and some have no sexual words at all. The guard makes the
  default setup refuse the clear cases. It does not make the model safe for children or for public use.
- **It sometimes refuses harmless questions** about children (3% of the hard test set above), mostly sex education
  and abuse reporting.
- **Images are not checked**, only text.
- **Replies are checked only once they have sexual words in a conversation about minors**, and in chunks: a few
  hundred characters can show before the guard stops a reply that drifts.
- **It runs on your own PC, so anyone can remove it** by editing the plugin. It's a guard for the default setup, not a
  lock against its owner.
- **The safety model is NVIDIA's**, with its own licence (OpenMDW-1.1 and the Gemma Terms of Use). It is downloaded by
  the installer (about 2.5 GB) and uses about 3 GB of RAM while Hermes runs a local model.
