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

## Requirements

- NVIDIA card with 12 GB or more, driver 580 or newer.
- 16 GB of RAM minimum, 32 GB recommended (the part of the chat memory that's not on the card lives there).
- About 30 GB of free disk.
