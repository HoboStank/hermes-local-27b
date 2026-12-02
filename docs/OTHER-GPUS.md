# Other GPUs (not tested by me)

The one-click installer refuses cards under 32 GB because the shipped settings keep the whole 262,144-token cache in
VRAM, which needs about 20 GB per model plus your desktop.

## What fits where

| Card | Kintsugi-27B | Mirai S 27B |
|---|---|---|
| 32 GB (RTX 5090) | Yes, one click (tested) | Yes, one click (tested) |
| 24 GB (RTX 4090, 3090) | Should work with Cary's tiered cache settings | Likely, with a shorter context |
| 16 GB (RTX 5070 Ti, 5080, 5060 Ti 16 GB, 4080) | Should work (Cary's launcher supports it) | Tight: weights are 10.4 GB; try a short context, maybe no vision |
| 12 GB (RTX 5070, 4070, 3060 12 GB) | Should work: Kintsugi is built for 12 GB cards and Cary lists the RTX 5070 | No: 10.4 GB of weights plus 0.9 GB for vision leaves no room |

Kintsugi's model file is 9.8 GB and Cary's engine keeps part of the long context in system RAM (a "tiered" cache),
which is how it fits the full 262K context on 12 GB. Mirai's file is 10.4 GB and its engine keeps the cache on the card.

The prebuilt Mirai engine in this repo's release runs on **every RTX 50 card** (they share compute 12.0), so on a
16 GB RTX 50 card you only need to lower the context, not rebuild anything.

## Manual setup

1. Run the installer with `-Models kintsugi` after temporarily lowering the VRAM check, or install manually
   (download the files listed in `install/install.ps1`).
2. **Kintsugi:** run Cary's `start-server.ps1 -DryRun` from the bundle; it prints the `--kv-vram-cells` value and the
   flags it would use for *your* card. Copy those into `kintsugi-launch.json` (replace `--kv-vram-cells 262144`, and on
   12 GB cards remove `--mmproj` or set it to CPU with `--no-mmproj-offload`).
3. **Mirai:** use the same idea with mirai-s-ada's launcher (`start-server.ps1` prints its VRAM line), or lower `-c`
   (context) in `mirai-launch.json`.

If you get it running on another card, open an issue with your card, the settings and the output of
`tests/run_refusal_test.py` and `tests/speed_test.py`, and I'll add it here with credit.
