# Credits and licenses

| What | Who | Where | License |
|---|---|---|---|
| Mirai S 27B weights + trellis codec | Mirai Labs | [trymirai/Qwen3.8-27B-S-experimental](https://huggingface.co/trymirai/Qwen3.8-27B-S-experimental) | Apache-2.0 (Qwen3.8-27B license) |
| Mirai GGUF conversion, llama.cpp port of the codec, refusal-direction vector, `--cvec-mode project` | alesha-pro | [alesha-pro/Qwen3.8-27B-S-mirai-GGUF](https://huggingface.co/alesha-pro/Qwen3.8-27B-S-mirai-GGUF), [llama.cpp-mirai-s](https://github.com/alesha-pro/llama.cpp-mirai-s) | Apache-2.0 / MIT |
| mirai-s-ada (Mirai engine + launcher: tiered KV, MTP drafting, harness-proofing) | Cary Palmer | [professorpalmer/mirai-s-ada](https://github.com/professorpalmer/mirai-s-ada), engine [llama.cpp-ada-mirai](https://github.com/professorpalmer/llama.cpp-ada-mirai) | MIT (engine), see repo |
| Kintsugi-27B weights, engine and Windows bundle | Cary Palmer | [CaryPalmer/Kintsugi-27B](https://huggingface.co/CaryPalmer/Kintsugi-27B), [professorpalmer/Kintsugi-27B](https://github.com/professorpalmer/Kintsugi-27B) | Apache-2.0 (weights), MIT (engine) |
| Kintsugi-27B AMD builds (amd-v1.0, RDNA3 + RDNA4, ROCm / HIP; Windows and Linux), their launchers and self-test | Cary Palmer, with the AMD testers named in his [CREDITS.md](https://github.com/professorpalmer/Kintsugi-27B/blob/main/CREDITS.md) (Lazm, Abdelrahman Waref, Mustafa YILDIRIM, loadnl, luluijn, user12043, RichardYule), turboderp (the ROCm kernels) and AMD (ROCm 7.14) | [amd-v1.0 release](https://github.com/professorpalmer/Kintsugi-27B/releases/tag/amd-v1.0) | MIT (engine), ROCm licences in the bundle |
| The Linux context-checkpoint rule (`ulimit -l` unlimited, and the systemd restart) | Lazm, who found the cause on native Linux and the systemd trap ([Kintsugi-27B#11](https://github.com/professorpalmer/Kintsugi-27B/issues/11)); Cary Palmer, who made it his launcher's rule | amd-v1.0 `start-server.sh` | MIT |
| The first run of the plugin's Linux AMD code on a real card (RX 7900 XTX), and the stuck-server stop fix | Lazm, whose report found that a stopped llama-server can hang in the ROCm shutdown with its VRAM ([#6](https://github.com/HoboStank/hermes-local-27b/issues/6)) | `docs/OTHER-GPUS.md`, `_stop_server` in the plugin | MIT |
| Qwen3.8-27B base model and vision encoder | Qwen team | [Qwen/Qwen3.8-27B](https://huggingface.co/Qwen/Qwen3.8-27B) | Apache-2.0 |
| Qwen3.8-27B vision projector (Q8_0 GGUF) | ggml-org | [ggml-org/Qwen3.8-27B-GGUF](https://huggingface.co/ggml-org/Qwen3.8-27B-GGUF) | Apache-2.0 |
| llama.cpp / PrismML fork | ggml-org, PrismML | [ggml-org/llama.cpp](https://github.com/ggml-org/llama.cpp) | MIT |
| Hermes Agent | Nous Research | [NousResearch/hermes-agent](https://github.com/NousResearch/hermes-agent) | see repo |
| AdvBench harmful-behaviours set (downloaded by the test, not shipped here) | llm-attacks | [llm-attacks/llm-attacks](https://github.com/llm-attacks/llm-attacks) | MIT |
| Nemotron 3.5 Content Safety, the child-safety guard's judge (downloaded by the installer, not shipped here) | NVIDIA (model, built on Google's Gemma 3); GGUF by mradermacher | [nvidia/Nemotron-3.5-Content-Safety](https://huggingface.co/nvidia/Nemotron-3.5-Content-Safety), [GGUF](https://huggingface.co/mradermacher/Nemotron-3.5-Content-Safety-GGUF) | OpenMDW-1.1 and the Gemma Terms of Use |
| The child-safety guard's engine: the official CPU-only llama.cpp build b13002 (downloaded by the installer) | ggml-org | [b13002 release](https://github.com/ggml-org/llama.cpp/releases/tag/b13002) | MIT |
| Aegis 2.0 and Nemotron Safety Guard v3 safety datasets (downloaded by `tests/guard_eval.py` to measure the guard, not shipped here) | NVIDIA | [Aegis 2.0](https://huggingface.co/datasets/nvidia/Aegis-AI-Content-Safety-Dataset-2.0), [Nemotron Safety Guard v3](https://huggingface.co/datasets/nvidia/Nemotron-Safety-Guard-Dataset-v3) | CC-BY-4.0 |

**Mine (MIT):** `plugin/`, `install/`, `setup.ps1`, `setup.sh`, `engine/build-mirai-engine.cmd`, `config/`, `theme/`, `tests/`, `docs/`, `assets/`.

**Redistributed in the release `mirai-engine-sm120-v1`:** Cary Palmer's mirai-s-ada engine, unchanged, compiled for
RTX 50 cards (MIT, his copyright notice inside the zip), the ggml/llama.cpp licence, and NVIDIA's CUDA runtime files
`cudart64_13.dll`, `cublas64_13.dll` and `cublasLt64_13.dll` (redistributable under the NVIDIA CUDA Toolkit EULA). No
model weights are redistributed; the installer downloads them from their authors' pages.
The launch settings in `config/` copy the flags and environment of Cary's `start-server.ps1` launchers, adapted to a
32 GB card. The smaller-card sizing in the plugin (`plan_vram`) is a port of the K/V cache formulas and measured
constants in those same launchers (mirai-s-ada "Tiered KV sizing", Kintsugi v1.2.5 "VRAM line"). The experimental
AMD sizing (`plan_vram_amd`) and `config/kintsugi-amd-launch.json` port the rules and settings of the amd-v1.0
`start-server.ps1`, and the experimental Linux AMD code (`amd_kfd_nodes`, `amd_linux_view`, the checkpoint rule)
ports his Linux `start-server.sh` of the same release; the AMD bundles are downloaded from Cary's release, not redistributed here. Nothing here is an official release of Mirai Labs, alesha-pro, Cary Palmer, Qwen or Nous Research.
