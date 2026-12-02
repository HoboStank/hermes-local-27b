# The Mirai engine

Mirai's weights use a compressed trellis format (custom ggml types 90-93). Stock llama.cpp, LM Studio, Ollama and
Hermes's own *Local Models* runtime can't load them. You need Cary Palmer's
[mirai-s-ada](https://github.com/professorpalmer/mirai-s-ada) engine (or alesha-pro's reference fork).

| Your card | What the installer does |
|---|---|
| **RTX 50** (compute 12.0) | Downloads the prebuilt engine from this repo's release [`mirai-engine-sm120-v1`](https://github.com/HoboStank/hermes-local-27b/releases/tag/mirai-engine-sm120-v1) (408 MB, SHA-256 checked), no build needed |
| **RTX 30 / RTX 40** (compute 8.6 / 8.9) | Downloads the prebuilt engine from [`mirai-engine-sm86-sm89-v1`](https://github.com/HoboStank/hermes-local-27b/releases/tag/mirai-engine-sm86-sm89-v1) (463 MB, SHA-256 checked): same source, built with `CMAKE_CUDA_ARCHITECTURES=86-real;89`. Cary's own release zip is RTX 40 only and its engine commit isn't public, so this repo uses one source for every card |
| **Anything else** (RTX 20...) | Builds from source if Visual Studio 2022 (C++) and the CUDA 13 toolkit are installed (about 30 min), otherwise installs Kintsugi only |

## The prebuilt RTX 50 engine

- **Source:** mirai-s-ada commit `b50ce0a`, engine `serve/bundle-20261120` at `07ba0c5` (the code of Cary's 20 Nov release),
  unchanged. `llama-server --version` prints `commit 07ba0c5`.
- **Built with:** [`engine/build-mirai-engine.cmd`](../engine/build-mirai-engine.cmd), MSVC 19.44, CUDA 13.1, on an RTX 5090.
- **SHA-256:** `4393a40974da7bc3b853eb2393ab34532c99c3c4a08772b835ce7bd7c7717be6` (also pinned in `install/install.ps1`).
- **Checked:** downloaded fresh from the release, checksum matched, the engine started and found the GPU.
- **Inside:** the engine, NVIDIA's three CUDA runtime DLLs, Cary's MIT licence, the ggml licence and the third-party notices.
  Windows may show a SmartScreen "unknown app" note because it isn't code-signed.
- Don't trust it? Build it yourself with the script above; compilers don't produce byte-identical files, so compare
  `--version` and the repo's tests rather than hashes.

## Building it yourself

Requirements: Visual Studio 2022 (or Build Tools) with "Desktop development with C++", the CUDA 13 toolkit, git. The
installer runs `engine/build-mirai-engine.cmd` with the same pinned commits. Afterwards it copies `cudart64_13.dll`,
`cublas64_13.dll` and `cublasLt64_13.dll` from the CUDA `bin\x64` folder next to `llama-server.exe`, so the engine
doesn't depend on PATH.

**Any prebuilt zip:** `install.ps1 -MiraiEngineZip <url or path> -MiraiEngineSha256 <sha>` skips the build.
