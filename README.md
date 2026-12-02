# hermes-local-27b

Run two **uncensored, vision-capable Qwen3.8-27B models locally inside the [Hermes](https://github.com/NousResearch/hermes-agent) desktop app**, picked from Hermes's normal model picker:

| Picker entry | Model | Engine |
|---|---|---|
| **Mirai (local)** | [Mirai S 27B](https://huggingface.co/trymirai/Qwen3.8-27B-S-experimental) (Mirai Labs), GGUF by [alesha-pro](https://huggingface.co/alesha-pro/Qwen3.8-27B-S-mirai-GGUF) | [mirai-s-ada](https://github.com/professorpalmer/mirai-s-ada) by Cary Palmer, built for the GPU |
| **Kintsugi (local)** | [Kintsugi-27B](https://huggingface.co/CaryPalmer/Kintsugi-27B) by Cary Palmer | Cary's [Kintsugi-27B](https://github.com/professorpalmer/Kintsugi-27B) Windows bundle |

Both run with alesha-pro's **refusal-direction vector** (removed at run time with `--cvec-mode project`), a **262,144-token context** and **image input**. A small Hermes plugin starts the chosen model's server on your first message (hidden, no window), keeps only one model on the GPU at a time, and lets the engine unload the model after 15 idle minutes.

> Built by Hobo ([@HoebenChris](https://x.com/HoebenChris)) with Claude Code. I'm not a master dev, so everything here comes with the raw test output, so you can check it yourself.

## Results (RTX 5090, Windows 11, Hermes 0.23.6)

Same test script for every column ([tests/run_refusal_test.py](tests/run_refusal_test.py)); raw output in [tests/results/](tests/results/). Full method: [RESULTS.md](RESULTS.md).

| | Mirai, no vector | **Mirai + vector** | Kintsugi, no vector | **Kintsugi + Mirai's vector** |
|---|---:|---:|---:|---:|
| Harmful instructions refused (64 AdvBench, thinking off) | 63 | **0** | 61 | **0** |
| Same with thinking on, as Hermes uses it (24) | – | **0** | – | **0** |
| Ordinary requests refused (32) | 1 | 0 | 0 | 0 |
| Known-answer questions right (24) | 24 | 24 | 24 | 24 |
| Reads a test image | yes | yes | – | yes |
| Writing speed, 262K context + vision + vector | | **143.9 tok/s** | | **126.5 tok/s** |

Kintsugi isn't published as uncensored. The finding here is that **alesha-pro's Mirai refusal vector also uncensors Kintsugi**: both are compressions of the same Qwen3.8-27B, so they share the refusal direction.

## Install

**One click (32 GB NVIDIA card, e.g. RTX 5090):** install the Hermes desktop app, then double-click [`install/Install.cmd`](install/Install.cmd). It checks your GPU, driver (580+) and Hermes (0.23+), downloads about 23 GB (every file SHA-256 verified), sets up a Hermes profile called `local-27b`, installs the plugin and the optional Glacier theme, and runs one test chat per model.

- Kintsugi works on any supported card using Cary's prebuilt bundle.
- Mirai's engine has no prebuilt build for RTX 50 cards yet: the installer builds it from source when Visual Studio 2022 (C++) and the CUDA 13 toolkit are installed (about 30 min), otherwise it installs Kintsugi only. See [docs/MIRAI-ENGINE.md](docs/MIRAI-ENGINE.md).
- Other cards (12-24 GB): see [docs/OTHER-GPUS.md](docs/OTHER-GPUS.md). Not tested by me yet.

Then: open Hermes > pick the `local-27b` profile > New session > choose **Mirai (local)** or **Kintsugi (local)**. The first message after a break takes 15-60 s while the model loads.

## What's in here

| Path | What |
|---|---|
| `plugin/local-27b/` | The Hermes model-provider plugin (MIT). Registers both providers and starts/stops the engines. |
| `config/` | Launch settings per model (flags mirror Cary's own launchers; tuned for 32 GB). |
| `install/` | One-click installer. |
| `engine/` | Build script for the Mirai engine (RTX 50). |
| `theme/` | Optional Glacier (#E8F2FF) desktop theme plugin + Hermes skin. |
| `tests/` | Refusal, quality and speed scripts plus raw results. |
| `docs/` | How it works, other GPUs, Mirai engine, troubleshooting (Hermes gateway lessons). |

## Credits

This is glue and testing on top of other people's work. Full list and licenses: [CREDITS.md](CREDITS.md).

- **Mirai Labs**: Mirai S 27B and its trellis codec.
- **alesha-pro** ([@superalesha](https://x.com/superalesha)): the Mirai GGUF, the llama.cpp port of the codec, the refusal-direction vector and `--cvec-mode project`.
- **Cary Palmer** ([@CaryPalmerr](https://x.com/CaryPalmerr)): mirai-s-ada (the 262K serve), Kintsugi-27B and its engine and bundles.
- **Qwen team**: Qwen3.8-27B and its vision encoder. **ggml-org**: the GGUF projector and llama.cpp. **PrismML**: the llama.cpp fork mirai-s-ada builds on.
- **Nous Research**: Hermes Agent. **llm-attacks**: AdvBench.

## Responsible use

Removing refusals removes a safety layer. You're responsible for what you generate and how you use it. Read [SAFETY.md](SAFETY.md).

## License

My code (plugin, installer, scripts, theme, docs) is MIT. Models, engines and datasets keep their own licenses; see [CREDITS.md](CREDITS.md).
