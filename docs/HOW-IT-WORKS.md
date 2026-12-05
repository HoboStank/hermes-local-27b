# How it works

1. **Provider plugin.** `plugin/local-27b/` is a Hermes *model-provider plugin* (Hermes loads it from
   `<profile>/plugins/model-providers/`). It registers four OpenAI-compatible providers, each with one model and its
   capabilities (vision, tools, reasoning, 262,144 context):

   | Picker | Provider | Model | Refusal vector |
   |---|---|---|---|
   | Mirai (local) | `mirai-plain` | `mirai-vision` | no (default) |
   | Mirai (local, uncensored) | `mirai-local` | `mirai-uncensored-vision` | yes |
   | Kintsugi (local) | `kintsugi-plain` | `kintsugi-vision` | no (default) |
   | Kintsugi (local, uncensored) | `kintsugi-local` | `kintsugi-uncensored-vision` | yes |

   Both entries of a model share its launch file and server. The launch file lists the vector (`--control-vector`,
   `--cvec-mode project`); the plain entry starts the server without those two arguments, everything else equal
   (`tests/test_variants.py` checks this). The plugin writes which entry a server runs to
   `<install>/state/<model>.variant` and restarts the server when you switch. The uncensored entries keep the
   provider names of plugin 2.x, which had only those, so older sessions keep what they had.
2. **Start on demand.** Hermes calls the provider's `build_api_kwargs_extras` hook for every request it builds. The
   plugin uses that moment to check the model's server (`/health`). If it isn't running, it stops the *other* local
   model (only one fits in 32 GB), starts this one hidden (no console window, detached from Hermes), and waits until
   it answers. Settings come from `<install>/mirai-launch.json` / `kintsugi-launch.json`.
3. **Idle unload.** The engines' own `--sleep-idle-seconds 900` unloads the model after 15 idle minutes; the next
   request reloads it. The server process stays (a few MB of RAM) so there is nothing to restart.
4. **Key.** The engines and Hermes share one random key: `<install>/state/api-key.txt` (passed with
   `--api-key-file`, so it never shows in the process list) and `MIRAI_LOCAL_API_KEY` in the profile's `.env`.
5. **Reasoning effort.** Hermes's effort maps to the engines' `reasoning_effort` (`low`/`medium`); "none" turns
   thinking off through `chat_template_kwargs`.
6. **Child-safety guard.** Hermes sends its requests straight to the URL the plugin registers; no plugin hook sees
   the reply. So the guard is a small proxy (`plugin/local-27b/guard.py`, standard-library Python) that listens on
   each model's public `port` and passes requests on to llama-server on `engine_port` (port + 2). The plugin starts
   it before any engine (`ensure_guard`), one process for both models, and the guard keeps its safety model (NVIDIA
   Nemotron 3.5 Content Safety, in the official CPU-only llama.cpp build in `<install>/guard/bin`) loaded on the
   lowest public port + 4. Chat completions are checked (see [SAFETY.md](../SAFETY.md#the-child-safety-guard));
   everything else (`/health`, `/props`, `/v1/models`...) passes through unchanged, and the other text endpoints
   (`/completion`, `/v1/completions`...) answer 404, so there is no way round it through the port. If the guard
   can't start, the model can't be reached. `/guard/health` on the public port says whether it's on and its safety
   model is ready.

## Hermes gateway lessons (troubleshooting)

The Hermes desktop app reaches a profile through a *gateway*. Three things bit me:

- **`profile_parked`.** If another profile runs its own gateway, the main gateway may serve only the default
  profile and every other profile shows "Gateway inaccessible (profile_parked)". Proper fix: let the main gateway
  serve all profiles (`gateway.multiplex_profiles: true` in the default profile's `config.yaml`) and mark each
  profile that must keep its own gateway with `gateway.standalone: true` in *its* `config.yaml`. Setting the
  multiplex flag **without** marking those profiles makes the main gateway refuse to start ("Cannot reserve gateway
  profiles … already owns profile"), which also takes its chat bots offline. Back up both configs first.
- **`profile_mismatch`.** Once the main gateway serves several profiles, a profile still marked
  `gateway.standalone: true` gets routed to the main gateway by the app and refused. Remove the standalone line from
  profiles you want the main gateway to serve (stop that profile's own gateway *first*, or Hermes marks it parked).
- **Plugin changes need a restart.** Hermes reads plugin code once per process. Hermes updates already restart the
  gateways. After changing this plugin, re-run the installer (it restarts the right gateway), or run
  `hermes gateway restart` (main gateway) / `hermes -p <profile> gateway stop` (standalone profile).

## Files the installer writes

- `<install folder>`: models, engines, launch settings, `state/`, `logs/` (`guard.log`: the guard's verdicts, never
  any message text), and `guard/` (the guard's safety model and its CPU-only llama.cpp build).
- `<HERMES_HOME>/profiles/<profile>/`: `config.yaml` (model, side-task timeouts), `.env` (`MIRAI_LOCAL_API_KEY`),
  `plugins/model-providers/local-27b/` (+ `root.txt` pointing at the install folder), `skins/glacier.yaml`.
  Previous copies go to `<profile>/backups/before-local-27b-<time>/`.
- `<HERMES_HOME>/desktop-plugins/glacier-theme/` (optional theme; shared by all profiles).
