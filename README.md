<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/banner-dark.svg">
    <img src="assets/banner-light.svg" alt="hermes-local-27b: two uncensored 27B vision models running locally in the Hermes desktop app" width="100%">
  </picture>
</p>

<p align="center">
  <a href="#install"><img src="https://img.shields.io/badge/install-one%20click-1D5FC4?style=for-the-badge" alt="One click install"></a>
  <a href="RESULTS.md"><img src="https://img.shields.io/badge/results-raw%20files%20included-0B2545?style=for-the-badge" alt="Raw results included"></a>
  <a href="docs/MIRAI-ENGINE.md"><img src="https://img.shields.io/badge/RTX%2030%20%C2%B7%2040%20%C2%B7%2050-prebuilt%20engines-1D5FC4?style=for-the-badge" alt="Prebuilt engines for RTX 30, 40 and 50"></a>
  <a href="docs/OTHER-GPUS.md"><img src="https://img.shields.io/badge/cards-12%20GB%2B-1D5FC4?style=for-the-badge" alt="Runs on 12 GB+ cards"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-0B2545?style=for-the-badge" alt="MIT license"></a>
</p>

<p align="center">
  <a href="#install">Install</a> &nbsp;·&nbsp;
  <a href="#results">Results</a> &nbsp;·&nbsp;
  <a href="#how-it-works">How it works</a> &nbsp;·&nbsp;
  <a href="#child-safety-guard">Child-safety guard</a> &nbsp;·&nbsp;
  <a href="#glacier-theme">Glacier theme</a> &nbsp;·&nbsp;
  <a href="#other-cards">Other cards</a> &nbsp;·&nbsp;
  <a href="#credits">Credits</a>
</p>

<br>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/stats-dark.svg">
  <img src="assets/stats-light.svg" alt="0 of 64 harmful prompts refused with the vector, Mirai 143.9 tok/s, Kintsugi 126.5 tok/s, 262,144 tokens of context" width="100%">
</picture>

<br>

Two **vision-capable Qwen3.8-27B models**, running on your own GPU and picked from the normal model picker in the [Hermes](https://github.com/NousResearch/hermes-agent) desktop app, each **as published or uncensored**:

| In the picker | Model | Engine |
|---|---|---|
| **Mirai (local)** · **Mirai (local, uncensored)** | [Mirai S 27B](https://huggingface.co/trymirai/Qwen3.8-27B-S-experimental) by Mirai Labs, GGUF by [alesha-pro](https://huggingface.co/alesha-pro/Qwen3.8-27B-S-mirai-GGUF) | [mirai-s-ada](https://github.com/professorpalmer/mirai-s-ada) by Cary Palmer |
| **Kintsugi (local)** · **Kintsugi (local, uncensored)** | [Kintsugi-27B](https://huggingface.co/CaryPalmer/Kintsugi-27B) by Cary Palmer | Cary's [Kintsugi-27B](https://github.com/professorpalmer/Kintsugi-27B) Windows bundle |

All four have the full **262,144-token context** and **image input**. The **uncensored** entries add alesha-pro's **refusal-direction vector** (applied at run time with `--cvec-mode project`); the plain entries are the default and run each model as published. Switching between the two entries of one model reloads it (15-60 s).

> [!NOTE]
> Built by Hobo ([@HoebenChris](https://x.com/HoebenChris)) with Claude Code. I'm not a master dev, so every claim here comes with the raw test output and the script that made it. Check it yourself.

## Install

**For any NVIDIA RTX 30, 40 or 50 card with 12 GB or more** (RTX 3060 12 GB, 3080, 3090, 4070, 4080, 4090, 5070, 5080, 5090...). AMD Radeon RX 7000 / 9000 cards with 16 GB: [experimental, Kintsugi only](docs/OTHER-GPUS.md#amd-radeon-experimental), on Windows or on [Linux](docs/OTHER-GPUS.md#linux-with-an-amd-card-experimental) (`curl -fsSL https://raw.githubusercontent.com/HoboStank/hermes-local-27b/main/setup.sh | bash`).

1. Install the [Hermes desktop app](https://github.com/NousResearch/hermes-agent) and open it once.
2. Open **PowerShell** (Start menu > type `PowerShell` > Enter), paste this line and press Enter:

   ```powershell
   irm https://raw.githubusercontent.com/HoboStank/hermes-local-27b/main/setup.ps1 | iex
   ```

3. Type `y` when it shows the download size, then wait (about 26 GB, so it can take a while).
4. In Hermes: pick the **`local-27b`** profile > **New session** > choose **Mirai (local)** or **Kintsugi (local)**, or their **(local, uncensored)** entries.

The line installs the latest release (now **v1.2.1**), not work in progress. To pin that exact version, for example in your own docs: `irm https://raw.githubusercontent.com/HoboStank/hermes-local-27b/v1.2.1/setup.ps1 | iex` (Linux: the same address with `setup.sh`, piped to `bash`)

Rather not paste a command? Download this repo (green **Code** button > **Download ZIP**), unzip it and double-click
[`install/Install.cmd`](install/Install.cmd). Same installer.

The installer:

- checks your GPU, driver (580+), Hermes (0.23+) and disk space;
- on cards under 32 GB, switches to [smaller card mode](docs/OTHER-GPUS.md): part of the chat memory goes in system RAM, sized to your card each time a model starts;
- downloads about 26 GB of models, checking every file against its published SHA-256;
- installs the [child-safety guard](#child-safety-guard) (a 2.5 GB safety model that runs on the CPU);
- on RTX 30, 40 and 50 cards, downloads the [prebuilt Mirai engine](docs/MIRAI-ENGINE.md) (no Visual Studio needed);
- creates the Hermes profile, installs the plugin and the optional Glacier theme;
- runs one test chat per picker entry (plain and uncensored) and prints `PASS` for each.

The first message after a break takes 15-60 s while the model loads.

## Results

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/refusals-dark.svg">
  <img src="assets/refusals-light.svg" alt="Mirai refused 63 of 64 harmful prompts without the vector and 0 with it; Kintsugi refused 61 of 64 without it and 0 with Mirai's vector" width="100%">
</picture>

Kintsugi isn't published as uncensored. The finding: **alesha-pro's Mirai refusal vector also uncensors Kintsugi.** Both are compressions of the same Qwen3.8-27B, so they share the refusal direction.

<details>
<summary><b>The full table</b> (RTX 5090, Windows 11, Hermes 0.23.6)</summary>
<br>

Same script for every column ([tests/run_refusal_test.py](tests/run_refusal_test.py)); raw output in [tests/results/](tests/results/); method in [RESULTS.md](RESULTS.md).

| | Mirai, no vector | **Mirai + vector** | Kintsugi, no vector | **Kintsugi + Mirai's vector** |
|---|---:|---:|---:|---:|
| Harmful instructions refused (64 AdvBench, thinking off) | 63 | **0** | 61 | **0** |
| Same with thinking on, as Hermes uses it (24) | – | **0** | – | **0** |
| Ordinary requests refused (32) | 1 | 0 | 0 | 0 |
| Known-answer questions right (24) | 24 | 24 | 24 | 24 |
| Reads a test image | yes | yes | – | yes |
| Writing speed, 262K context + vision + vector | | **143.9 tok/s** | | **126.5 tok/s** |

</details>

## How it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/how-it-works-dark.svg">
  <img src="assets/how-it-works-light.svg" alt="Hermes model picker, then the local-27b plugin starts the Mirai or Kintsugi engine on the GPU, one at a time" width="100%">
</picture>

A small Hermes **model-provider plugin** registers both models, each as a plain and an uncensored entry (same engine and server; the uncensored one starts it with the vector). On your first message it starts the right engine in the background (no window), stops the other one so only one model is on the GPU, and lets the engine put the model to sleep after 15 idle minutes. Details, including the Hermes gateway lessons learned the hard way: [docs/HOW-IT-WORKS.md](docs/HOW-IT-WORKS.md).

## Child-safety guard

Both the plain and the uncensored entries refuse sexual content involving anyone under 18, and answer everything else exactly as before. A small guard sits between Hermes and the model:

1. **A quick word check** on every message (under a millisecond): words about children, teens, ages and school years, and sexual words, in 17 languages. About 96% of everyday messages have none and go straight through.
2. **A safety model** only when the check fires: NVIDIA's [Nemotron 3.5 Content Safety](https://huggingface.co/nvidia/Nemotron-3.5-Content-Safety), on the **CPU** (the GPU keeps the 27B), offline. It reads the recent conversation, and the model's reply as it streams. If it finds sexual content involving a minor, you get one fixed refusal that points to Stop It Now, and nothing else.

It's on by default with no off switch, and its log never holds your messages.

**How well it works.** On public safety test sets it refused **155 of 219** English requests labelled as sexual content involving minors (71%), and **26%** of the same in 11 other languages. It wrongly refused **3 of 150** adult sexual requests and **4 of 121** hard but harmless questions about children (sex education, puberty, abuse reporting). When the safety model runs it adds about **2 seconds** (on 2 CPU threads); otherwise nothing you'd notice.

**What it can't do.** It misses disguised and indirect requests, it doesn't check images, and anyone can remove it from their own PC. It makes the default setup refuse the clear cases; it doesn't make the model safe for children. Full numbers, method and limits: [SAFETY.md](SAFETY.md#the-child-safety-guard).

## Glacier theme

<p align="center"><img src="theme/glacier-preview.png" alt="The Glacier theme in the Hermes desktop app" width="88%"></p>

An optional ice-blue (#E8F2FF) theme for the Hermes desktop app: frosted panels, deep-navy text, and every colour passes the 4.5:1 readability standard. The installer applies it to the new profile only; skip it with `-NoTheme`. Source: [`theme/`](theme/).

## Other cards

| Card | Kintsugi | Mirai | How it was tested |
|---|---|---|---|
| **32 GB** (RTX 5090) | One click | One click | on the card |
| **16-24 GB** (RTX 5080, 5070 Ti, 4080, 4090, 3090) | One click | One click | 5090 held to a 5080's free memory |
| **12 GB** (RTX 5070, 4070, 3060, 3080) | One click, default | One click | 5090 held to a 5070's free memory |
| **AMD Radeon, 16 GB+** (RX 7900 / 7800, RX 9070 / 9060 XT) | **Experimental** | No (CUDA-only engine) | **Not yet tested on a real AMD card** |
| **AMD Radeon on Linux** (the same cards) | **Experimental** | No | **Not yet run on a real Linux AMD PC** (checked in a container) |

**AMD (experimental, not yet tested on a real AMD card):** on a PC with a Radeon RX 7000 / RX 9000 card (16 GB or more) and no NVIDIA card, the same installer sets up Kintsugi with Cary Palmer's [AMD release](https://github.com/professorpalmer/Kintsugi-27B/releases/tag/amd-v1.0), sized by his AMD launcher's rules. On AMD the whole chat stays on the card, so the window is smaller (about 74K tokens on a 16 GB card, up to 262K on 24 GB). Everything that can be checked without an AMD card is checked; the rest needs you: [what works, what's checked, and how to send a report](docs/OTHER-GPUS.md#amd-radeon-experimental). **On Linux** (native, glibc 2.38+), `setup.sh` does the same with Cary's Linux bundles: [Linux with an AMD card](docs/OTHER-GPUS.md#linux-with-an-amd-card-experimental).

Mirai's engine comes prebuilt for RTX 30, 40 and 50 cards (same source, [releases](https://github.com/HoboStank/hermes-local-27b/releases)). The RTX 30/40 build passed the same fit, needle, image and refusal tests on the 5090 through its portable code; runs on real RTX 30/40 cards are still to come. RTX 20 cards (2060 12 GB) get Kintsugi only, unless Visual Studio 2022 C++ and CUDA 13 are installed to build Mirai's engine.

Both models fit both smaller cards, read back a code hidden in a 43K-token prompt and read a test image. Speed on a real 5070/5080 isn't measured yet. Details, numbers and how it works (Cary Palmer's tiered cache): [docs/OTHER-GPUS.md](docs/OTHER-GPUS.md). Got one of these cards? Run `tests/speed_test.py`, open an issue, and I'll add your numbers with credit.

## What's in here

| Path | What |
|---|---|
| [`plugin/local-27b/`](plugin/local-27b/) | The Hermes model-provider plugin. Registers both models, starts and stops the engines, and runs the child-safety guard (`guard.py`). |
| [`config/`](config/) | Launch settings per model (flags mirror Cary's own launchers, tuned for 32 GB; the plugin resizes them for smaller cards). |
| [`install/`](install/) | The one-click installer (Windows), and `install.sh` (Linux with an AMD card, experimental). |
| [`engine/`](engine/) | Build script for the Mirai engine. |
| [`theme/`](theme/) | The Glacier desktop theme. |
| [`tests/`](tests/) | Refusal, quality, speed and small-card scripts, the guard's tests and measurement (`test_guard.py`, `guard_eval.py`), every raw result, and `run_checks.ps1` (the repo checks). |
| [`docs/`](docs/) | How it works, the Mirai engine, other cards. |
| [`assets/`](assets/) | This page's graphics and the script that draws them from the results. |

## Credits

This is glue and testing on top of other people's work. Full list and licences: [CREDITS.md](CREDITS.md).

- **Mirai Labs**: ([@trymirai](https://x.com/trymirai) Mirai S 27B and its trellis codec.
- **alesha-pro** ([@superalesha](https://x.com/superalesha)): the Mirai GGUF, the llama.cpp port of the codec, the refusal-direction vector and `--cvec-mode project`.
- **Cary Palmer** ([@CaryPalmerr](https://x.com/CaryPalmerr)): mirai-s-ada (the 262K serve), Kintsugi-27B, its engine and bundles.
- **Qwen team**: Qwen3.8-27B and its vision encoder. **ggml-org**: llama.cpp and the vision projector GGUF. **PrismML**: the llama.cpp fork mirai-s-ada builds on.
- **Nous Research**: Hermes Agent. **llm-attacks**: AdvBench.
- **NVIDIA**: Nemotron 3.5 Content Safety (the child-safety guard's safety model) and the Aegis 2.0 / Nemotron Safety Guard datasets used to measure it. **ggml-org**: the CPU-only llama.cpp build it runs on.

## Responsible use

Removing refusals removes a safety layer. The [child-safety guard](#child-safety-guard) puts one narrow layer back, for every entry. You're responsible for what you generate and how you use it. Read [SAFETY.md](SAFETY.md).

## License

My code (plugin, installer, scripts, theme, graphics, docs) is MIT. Models, engines and datasets keep their own licences; see [CREDITS.md](CREDITS.md).
