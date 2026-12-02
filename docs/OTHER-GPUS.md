# Other GPUs (not tested by me)

The one-click installer refuses cards under 32 GB because the shipped settings keep the whole 262,144-token cache in
VRAM, which needs about 20 GB per model plus your desktop. On smaller cards:

1. Run the installer with `-Models kintsugi` after temporarily lowering the check, or install manually
   (download the files listed in `install/install.ps1`).
2. Use **Kintsugi**: Cary's engine keeps part of the cache in system RAM (a "tiered" cache). Run his
   `start-server.ps1 -DryRun` from the bundle; it prints the `--kv-vram-cells` value and the flags it would use for
   *your* card. Copy those into `kintsugi-launch.json` (replace `--kv-vram-cells 262144` and remove `--mmproj` on
   12 GB cards or set it to CPU with `--no-mmproj-offload`).
3. For **Mirai** use the same idea with mirai-s-ada's launcher (`start-server.ps1` prints its VRAM line), or lower
   `-c` (context) in `mirai-launch.json`.

If you get it running on another card, open an issue with your card, the settings and the output of
`tests/run_refusal_test.py` and `tests/speed_test.py`, and I'll add it here with credit.
