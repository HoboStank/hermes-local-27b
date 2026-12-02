# The Mirai engine

Mirai's weights use a compressed trellis format (custom ggml types 90-93). Stock llama.cpp, LM Studio, Ollama and
Hermes's own *Local Models* runtime can't load them. You need Cary Palmer's
[mirai-s-ada](https://github.com/professorpalmer/mirai-s-ada) engine (or alesha-pro's reference fork).

- **RTX 40 cards:** Cary's release zip (`mirai-s-bundle-win-x64.zip`) is built for sm_89. Unzip its `bin\` contents
  into `<install>\build\bin\` and re-run the installer.
- **RTX 50 cards (and others):** build from source. Requirements: Visual Studio 2022 (or Build Tools) with
  "Desktop development with C++", the CUDA 13 toolkit, git. The installer does this automatically when those are
  present (`engine/build-mirai-engine.cmd`, about 30 min); it pins mirai-s-ada commit `b50ce0a` with the engine at
  `serve/bundle-20261120` (`07ba0c5`), the code of Cary's 20 Nov release.
- **A prebuilt zip:** `install.ps1 -MiraiEngineZip <url or path> -MiraiEngineSha256 <sha>` skips the build.

After building, copy `cudart64_13.dll`, `cublas64_13.dll` and `cublasLt64_13.dll` from the CUDA `bin\x64` folder next to
`llama-server.exe` (the installer does this) so the engine doesn't depend on PATH.
