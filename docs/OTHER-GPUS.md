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
12 GB cards, and graphics built into Ryzen processors. Linux comes later, as a separate step.

**Install** (from the first release after v1.0.0, which is NVIDIA-only): the same setup line or `Install.cmd`, with the newest AMD driver (AMD Software: Adrenalin Edition). The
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

## Requirements

- NVIDIA card with 12 GB or more, driver 580 or newer. Or (experimental) an AMD Radeon RX 7000 / RX 9000 card with
  16 GB or more and the AMD Software: Adrenalin Edition driver.
- 16 GB of RAM minimum, 32 GB recommended (the part of the chat memory that's not on the card lives there).
- About 30 GB of free disk.
