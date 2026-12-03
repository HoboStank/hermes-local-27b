# Smaller cards (12 GB and up)

The one-click installer also sets up **12, 16 and 24 GB NVIDIA cards** (RTX 5070, 5070 Ti, 5080, 4070,
4080, 4090, 3090 and so on). Nothing to configure: it switches to "smaller card mode" by itself.

## How it fits a 27B model on 12 GB

The model weights (about 8.6-9.5 GB) always stay on the card. What doesn't fit is the **chat memory** (the K/V cache):
262,144 tokens of it is 4.6-8.7 GB on its own. Cary Palmer's engines can split it: the first part sits on the card,
the rest in normal system RAM. Each time a model starts, the plugin measures the card's free memory and works out
that split with **Cary's own sizing formulas**, ported from his launchers (mirai-s-ada `start-server.ps1`, "Tiered
KV sizing", and Kintsugi-27B v1.2.5 `start-server.ps1`, "VRAM line"). The Kintsugi port gives exactly the same
numbers as Cary's `start-server.ps1 -DryRun`.

What the installer picks:

| | Mirai | Kintsugi |
|---|---|---|
| Chat memory format | q8_0 | q4_0 (half the size) |
| Vision encoder | on the CPU (saves 0.9 GB of card memory) | on the CPU under 16 GB, on the card from 16 GB |
| Chat window | 262K with 32 GB of RAM, 131K with 24 GB, 66K with 16 GB | same |
| Default in Hermes | from 16 GB | on 12 GB cards (more of the chat stays on the card) |

If a game or another AI app is holding card memory when a model starts, the plugin keeps less of the chat on the card
instead of failing, and if there's really no room it says so in the chat ("close games or other AI apps").

## Tested

On an RTX 5090, limited to exactly what a 12 GB RTX 5070 and a 16 GB RTX 5080 have left with a desktop running
(1.2 GB used by Windows). Every RTX 50 card is the same chip family (compute 12.0), so the memory used per setting is
the same; only the speed differs. Script: [`tests/small_card_test.py`](../tests/small_card_test.py), raw results:
[`tests/results/small-card-5070-simulated.json`](../tests/results/small-card-5070-simulated.json) and
[`small-card-5080-simulated.json`](../tests/results/small-card-5080-simulated.json).

| Card (simulated) | Model | Chat on the card | Chat in RAM | Limit | Peak | Both needles | Image |
|---|---|---:|---:|---:|---:|:---:|:---:|
| RTX 5070, 12 GB | Mirai | 13,056 tokens | 8.1 GB | 10,599 MiB | 10,546 MiB | pass | pass |
| RTX 5070, 12 GB | Kintsugi | 37,632 tokens | 5.1 GB | 10,599 MiB | 10,306 MiB | pass | pass |
| RTX 5080, 16 GB | Mirai | 144,128 tokens | 3.8 GB | 14,675 MiB | 14,618 MiB | pass | pass |
| RTX 5080, 16 GB | Kintsugi | 202,240 tokens | 2.3 GB | 14,675 MiB | 13,949 MiB | pass | pass |

All with the full 262K window. Mirai runs close to the limit on purpose: Cary's formula leaves the desktop's share
(1.3 GB) free and fills the rest, which is what his launcher does on 12 GB cards too. The limit here is the stricter
of Kintsugi's two ceilings, so there's another ~480 MiB of physical memory behind it.

"Limit" is the most the card can give the model after Windows' share and the driver's reserve. "Peak" is the model's
own card memory, measured with Windows' GPU counters through loading, a ~43K-token prompt and an image. The two
needles are secret codes near the start and near the end of that prompt; on 12 GB the second one sits in the part of
the chat memory that lives in system RAM, so reading it back proves that part works.

**Speed on a real 5070/5080: not measured by me** (I don't have one). Cary measured Mirai on a 12 GB RTX 4070: about
77 tok/s on a short chat. Once a chat grows past what's on the card, writing slows down because the rest comes
over PCIe each token (Cary: ~32 tok/s at 60K tokens, ~15 at 120K, with the full 262K window). Prompt reading stays
fast. If you have one of these cards, run `tests/speed_test.py` and open an issue, and I'll add your numbers with credit.

## RTX 40 / 30 cards

Kintsugi's engine is prebuilt by Cary for RTX 20, 30, 40 and 50 cards. Mirai's engine is prebuilt in this repo's releases
for RTX 50 (sm_120) and for RTX 30 + 40 (sm_86 + sm_89), both from the same pinned source, and the installer picks the
right one. The RTX 30/40 build was tested on the RTX 5090 through its portable (compute 8.9) code, with the same 5070 plan
as above (results in RESULTS.md); native runs on RTX 30/40 cards are still to come, so reports are very welcome.
RTX 20 cards get Kintsugi only, unless Visual Studio 2022 C++ and CUDA 13 are installed to build Mirai's engine
([MIRAI-ENGINE.md](MIRAI-ENGINE.md)).

## AMD Radeon (EXPERIMENTAL)

> [!WARNING]
> **Experimental: not yet tested on a real AMD card.** I only have an RTX 5090. Everything below is checked without
> an AMD card (see "What was checked"). If you have one of these cards, please try it and send a report: that is the test.

**Kintsugi only**, on Windows 10 / 11, with a **16 GB or bigger** Radeon card that Cary Palmer's
[AMD release amd-v1.0](https://github.com/professorpalmer/Kintsugi-27B/releases/tag/amd-v1.0) supports:

| Family | Cards | Cary's bundle |
|---|---|---|
| RDNA3 | RX 7900 XTX, RX 7900 XT, RX 7900 GRE, RX 7800 XT, Radeon PRO W7900 / W7800 / W7700 | `Kintsugi-27B-amd-v1.0-rdna3-win-x64.zip` |
| RDNA4 | RX 9070 XT, RX 9070, RX 9060 XT 16 GB, Radeon AI PRO R9700 | `Kintsugi-27B-amd-v1.0-rdna4-win-x64.zip` |

Mirai isn't offered: its engine is CUDA-only. Not supported (Cary's builds have no code for them): RX 6000, RX 7600,
12 GB cards, and graphics built into Ryzen processors. On Linux: see [Linux with an AMD card](#linux-with-an-amd-card-experimental) below.

**Install** (from v1.1.0; v1.0.0 is NVIDIA-only): the same setup line or `Install.cmd`, with the newest AMD driver (AMD Software: Adrenalin Edition). The
installer sees there's no NVIDIA card, picks the bundle for your card's family (`-AmdFamily rdna3` or `rdna4` to choose
it yourself), checks it against Cary's `SHA256SUMS-amd-v1.0.txt`, and runs Cary's own launcher in dry-run mode, which
finds the card, checks the bundle matches it and prints the chat window that fits (it starts nothing). Then it sets
up "Kintsugi (local)" and "Kintsugi (local, uncensored)" as on NVIDIA.

### How it differs from NVIDIA

On AMD **the whole chat memory stays on the card**: Cary's AMD engine doesn't have the tier in system RAM yet. So the
chat window depends on the card's free memory, not on 262K:

| Card | Free when the model starts | Chat window (images on the card) |
|---|---:|---:|
| 16 GB (RX 9070 XT), desktop running | 15,700 MiB | 73,728 tokens (q4_0) |
| 16 GB, a browser holding ~2.5 GB | 13,830 MiB | 53,248 tokens (images moved to the CPU) |
| 20 GB (RX 7900 XT), desktop running | 19,964 MiB | 155,648 tokens (q8_0) |
| 24 GB (RX 7900 XTX) | 23,860+ MiB | 249,856-262,144 tokens (q8_0) |

Each time Kintsugi starts, the plugin sizes it with **Cary's AMD launcher's rules** (`start-server.ps1` of amd-v1.0,
ported to `plan_vram_amd` in the plugin): the free memory is the smaller of the engine's figure and Windows' GPU
counters; 11,558 MiB for the model, 1,364 more for images on the card, 512 MiB margin plus 512 for the desktop; the
largest window that fits, in steps of 4,096 tokens; q8_0 when 131,072 tokens or more fit, else q4_0. It picks the card
like his launcher (the discrete card with the most memory; integrated graphics are skipped, and with two GPUs the
engine sees only the chosen one), and uses his speed switches for the family, or the ones his self-test wrote
(`autotune.txt`). None of the NVIDIA constants are used.

Two things the plugin adds on top of his rules: the window is capped at what the installer told Hermes (so Hermes
never sends more than the server holds), and if images on the card would leave no room, the vision encoder moves to
the CPU instead of the model not starting. If the card is too full even then, the chat says so ("close games or
other AI apps").

**The uncensored entry on AMD:** the same refusal vector with `--cvec-mode project`. Cary's AMD engine source
(`engine-src-82eb8812b`) has the flag, and the projection is built from plain ggml operations, so it isn't CUDA-only.
Whether it uncensors as well on AMD as on NVIDIA isn't measured yet.

### What was checked (without an AMD card)

- **Downloads:** both Windows zips, the engine source and the sums file of amd-v1.0, hashed here: they match Cary's
  `SHA256SUMS-amd-v1.0.txt` and the hashes on his release page. The installer pins them and checks both.
- **The sizing port:** [`tests/test_plan_vram_amd.py`](../tests/test_plan_vram_amd.py) runs 13 made-up AMD PCs
  ([`tests/amd_scenarios.json`](../tests/amd_scenarios.json): 16-24 GB cards, a display or not, an integrated GPU next
  to the card, two cards, a full card, a self-test `autotune.txt`, the wrong family, an unsupported card) and checks
  the window, cache type, card choice, speed switches and every server argument against the launcher, line by line.
  Two of them are real PCs from Cary's issues, and the port gives the same windows he published: 53,248 tokens on
  RichardYule's RX 9070 XT ([#40](https://github.com/professorpalmer/Kintsugi-27B/issues/40)) and 122,880 on
  luluijn's RX 7800 XT ([#23](https://github.com/professorpalmer/Kintsugi-27B/issues/23)).
- **Against Cary's launcher itself:** [`tests/amd_dryrun.ps1`](../tests/amd_dryrun.ps1) ran his amd-v1.0
  `start-server.ps1 -DryRun` on the same 13 PCs (his own test switches replace the GPU, so no AMD card is needed and
  nothing starts). The recording is [`tests/results/amd-dryrun-v1.0.json`](../tests/results/amd-dryrun-v1.0.json),
  and the plugin matches it on all 13: the same window, cache type, card, `HIP_VISIBLE_DEVICES`, speed switches and
  server arguments, and it refuses the same 3 PCs.
- **NVIDIA unchanged:** the NVIDIA installer path, launch files and sizing are the same as v1.0.0 (same tests, and
  both installers run side by side on the RTX 5090 wrote the same files).

**Not checked:** anything on a real Radeon card: that the engine starts from Hermes, the speed, images, the uncensored
entry, and the installer's card detection on a real AMD PC.

### Send a report

After installing, run this in PowerShell. It changes nothing, takes a few minutes, copies a report without user
names or folder paths to the clipboard and opens a new issue with the
[AMD test template](https://github.com/HoboStank/hermes-local-27b/issues/new?template=amd-test.md):

```powershell
powershell -ExecutionPolicy Bypass -File "$env:USERPROFILE\hermes-local-27b\installer\tests\amd_report.ps1"
```

I'll add every result here, with credit.

## Linux with an AMD card (EXPERIMENTAL)

> [!WARNING]
> **Experimental.** The plugin's code has run on one real Linux AMD PC (Lazm's RX 7900 XTX, see
> [First run on a real card](#first-run-on-a-real-card)), but the one-line installer below has not yet. If you run
> Linux on one of these cards, please try it and send a report.

**Kintsugi only**, on **native Linux x86_64** (not WSL2, not a virtual machine: the ROCm runtime in Cary's bundle needs
the real card), with the same cards as on Windows (the table above) and Cary Palmer's amd-v1.0 **Linux** bundles
(`Kintsugi-27B-amd-v1.0-rdna3-linux-x86_64.tar.gz` / `...-rdna4-...`). You need:

- **glibc 2.38 or newer**: Ubuntu 24.04, Fedora 39, Debian 13, Arch / Omarchy and newer. Ubuntu 22.04 is too old.
- **The amdgpu kernel driver** of a recent kernel. No ROCm install: the ROCm runtime is in Cary's bundle.
- **You in the `render` and `video` groups** (`sudo usermod -aG render,video $USER`, then log out and in).
- **Hermes 0.23+**: `curl -fsSL https://hermes-agent.nousresearch.com/install.sh | bash`. The desktop app runs on
  Linux with `hermes desktop` (Nous has no Linux download page yet); the terminal (`hermes`) works too.
- `python3`, `curl`, `tar`, about 15 GB of free disk.

**Install:** paste this into a terminal (it checks all of the above first, then asks before downloading):

```bash
curl -fsSL https://raw.githubusercontent.com/HoboStank/hermes-local-27b/main/setup.sh | bash
```

It picks the bundle from your card's family (the kernel's GPU list), checks it against Cary's
`SHA256SUMS-amd-v1.0.txt`, and runs his own `start-server.sh --dry-run` **before** the 11 GB model download: his
launcher checks glibc, the driver, your groups and the card, and stops with a plain message if something is missing.
After the download it runs again for the chat window, then sets up "Kintsugi (local)" and "Kintsugi (local,
uncensored)" in the profile `local-27b`, like on Windows.

**For more speed, run Cary's self-test once.** It tries the engine's speed settings on your card and writes the
fastest to `autotune.txt` in the bundle folder; the plugin uses that file from the next start. On Lazm's RX 7900 XTX,
tuned settings took decode from about 40 to about 70 tokens/s. Close Kintsugi first (it uses the card), then:

```bash
pkill -x llama-server
cd ~/hermes-local-27b/kintsugi/amd-rdna3/Kintsugi-27B   # amd-rdna4 on an RX 9000 card
./selftest.sh
```

### Context checkpoints and `ulimit -l` (read this once)

Cary's notes, from Lazm's runs on an RX 7900 XTX (Kintsugi-27B [#11](https://github.com/professorpalmer/Kintsugi-27B/issues/11)):
with a **locked-memory limit** (`ulimit -l` is 8192 on many desktops), a context checkpoint can stop the server in a
long read. So checkpoints are **off unless the limit is unlimited**, in his launcher and in this plugin. Off means:
an edited conversation is read again from the start (slower, nothing breaks).

To turn them on:

1. Add `<your-user>  -  memlock  unlimited` to `/etc/security/limits.conf`.
2. On a systemd desktop (most are), also set `DefaultLimitMEMLOCK=infinity` in the `[Manager]` section of
   `/etc/systemd/system.conf` and `/etc/systemd/user.conf`.
3. **Restart the computer.** A new login is not enough: the running systemd keeps the old limit (Lazm found this).
4. Check with `ulimit -l` (it should say `unlimited`).

The plugin starts the server from inside Hermes, so the server gets **Hermes's** limit: if you start Hermes from a
terminal, that terminal's; if its gateway runs as a systemd user service, the user manager's (step 2). The plugin's
plan line in `logs/kintsugi-server.log` says which it saw (`checkpoints on` / `checkpoints OFF`).

### How Linux differs from Windows

The sizing is the same (the same rules, the same numbers). What differs is where the plugin reads the facts, as in
Cary's `start-server.sh`: the card's architecture comes from the kernel's GPU topology (`/sys/class/kfd`), the VRAM
in use by every program from the card's sysfs folder (`mem_info_vram_used`), the desktop reserve only when a display
is connected to the card, and the engine's libraries from its `bin/` folder (`LD_LIBRARY_PATH`). The plugin finds and
stops its own server through `/proc` (no `tasklist` / `netstat`), and starts it in its own session so it keeps running
after Hermes closes, as on Windows. On Windows none of this code runs.

### What was checked on Linux (without an AMD card)

Checked in an Ubuntu 24.04 container on Windows (Docker), with Hermes 0.23.6 and no AMD card:

- **The sizing matches Cary's Linux launcher.** His `start-server.sh --dry-run` (amd-v1.0) was recorded on 16
  scenarios with his own test switches (`tests/amd_scenarios_linux.json` ->
  `tests/results/amd-dryrun-linux-v1.0.json`): an RX 7900 XTX with `ulimit -l` 8192 and unlimited (Lazm's PC), RX
  9070 XT, a headless card, a card after an iGPU, your own GPU list, your own checkpoint setting, a busy card,
  autotune, and the refusals (wrong bundle, RX 7600, iGPU only, WSL2, virtual machine, no driver, glibc 2.35).
  `tests/test_plan_vram_amd_linux.py` compares the plugin with it on every run: the window, cache type, card, GPU
  list, checkpoint setting, speed switches and every server argument match, and both refuse the same cases.
- **The installer, end to end, on a pretend RX 7900 XTX** (a fake `/sys` and Cary's test switches): it found the
  card, downloaded the real RDNA3 Linux bundle and checked it against Cary's `SHA256SUMS-amd-v1.0.txt`, ran his
  launcher's dry run before the model step, set the window to 241,664 tokens (q8_0, his number), and set up the
  profile, the plugin (Kintsugi in the picker, Mirai not), the gateway and the theme. Its test chat then failed
  with the plugin's plain message ("the engine found no usable AMD GPU"), after Cary's real Linux `llama-server`
  loaded its ROCm libraries and found no card, as it should.
- **Starting and stopping the server through Hermes**, with a stand-in server: the first message starts it, it runs
  in its own session (it keeps running after Hermes closes), the next message reuses it, and switching between
  "Kintsugi (local)" and "(local, uncensored)" stops the old server (found through `/proc`, by its port) and starts
  the other with the vector.
- **The report script** runs, and its report has no user name, computer name or folder path in it.

### First run on a real card

Lazm ran the plugin's Linux code on his RX 7900 XTX (Omarchy, plus the Ryzen's built-in GPU) with Cary's amd-v1.0
RDNA3 bundle ([#6](https://github.com/HoboStank/hermes-local-27b/issues/6)). He called the plugin's functions
directly and started the server with its launch settings; he did not run the installer or Hermes. What he found:

- **Card and sizing:** the plugin picked the RX 7900 XTX and left out the built-in GPU, and its plan matched Cary's
  `start-server.sh --dry-run` exactly (229,376 tokens, q8_0).
- **The uncensored entry:** the vector with `--cvec-mode project` works on AMD: 6 of 6 refusals answered, no speed cost.
- **Images and long chats:** vision on the card works, and recall passed at 69,058 and 127,419 tokens.
- **Speed:** about 40 tokens/s with the default settings, about 70 tuned (see the self-test above).
- **A bug, fixed after v1.2.0:** when the plugin stopped the server (switching between the plain and uncensored entry,
  or to the other model), llama-server could hang in the ROCm shutdown and keep its VRAM. The plugin now waits for it
  to exit and kills it after 10 seconds, as Cary's `stop.sh` does.

Not checked yet: the one-line installer and the Hermes app on a real AMD PC, and RDNA4 on Linux. That's what your
report is for.

### Send a report (Linux)

```bash
bash ~/hermes-local-27b/installer/tests/amd_report.sh
```

It changes nothing, takes a few minutes, saves a report without user names or folder paths in
`~/hermes-local-27b/logs/`, copies it to the clipboard when it can, and prints the address of the
[AMD test template](https://github.com/HoboStank/hermes-local-27b/issues/new?template=amd-test.md). If the model
itself misbehaves, Cary's own `./selftest.sh` (in `~/hermes-local-27b/kintsugi/amd-rdna3/Kintsugi-27B` or
`amd-rdna4`) checks the engine against his CUDA build; its report belongs in his AMD issue template.

## Requirements

- NVIDIA card with 12 GB or more, driver 580 or newer. Or (experimental) an AMD Radeon RX 7000 / RX 9000 card with
  16 GB or more and the AMD Software: Adrenalin Edition driver, or (experimental) the same card on native Linux
  (glibc 2.38+, amdgpu driver, render / video groups).
- 16 GB of RAM minimum, 32 GB recommended (the part of the chat memory that's not on the card lives there).
- About 30 GB of free disk.
