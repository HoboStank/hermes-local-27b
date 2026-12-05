#!/usr/bin/env bash
# hermes-local-27b installer for Linux with an AMD Radeon card. EXPERIMENTAL: not yet run on a real Linux AMD PC.
#
# Sets up "Kintsugi (local)" in Hermes, and "Kintsugi (local, uncensored)" (the same model with alesha-pro's refusal
# vector). Mirai's engine is CUDA-only, so AMD PCs get Kintsugi only. The engine is Cary Palmer's Kintsugi-27B amd-v1.0
# Linux bundle for the card's family (RDNA3 or RDNA4); his own launcher checks the system and the card in a dry run
# (it starts nothing) and gives the chat window: on AMD the whole chat stays on the card.
#
#   bash install/install.sh [--install-dir DIR] [--profile local-27b] [--yes] [--amd-family rdna3|rdna4]
#                           [--reuse-from DIR] [--port-base 18093] [--no-theme] [--no-smoke-test]
#
# Needs: native Linux x86_64 (not WSL2, not a VM), glibc 2.38+ (Ubuntu 24.04, Fedora 39, Arch / Omarchy ...), the
# amdgpu kernel driver (no ROCm install: the runtime is in the bundle), this user in the render and video groups,
# an RX 7000 / RX 9000 / Radeon PRO W7000 / AI PRO card with 16 GB or more, Hermes 0.23+ (hermes on PATH), python3,
# curl, tar, sha256sum, about 15 GB of free disk. Nothing is deleted; every download is SHA-256 verified.
# NVIDIA cards on Linux: not supported by this installer yet (the Windows installer supports them).
#
# Test hooks (tests in a container without an AMD card only; with Cary's KINTSUGI_TEST_* variables for his launcher):
#   HL27B_TEST_SYSFS=<folder>   a fake /sys (class/kfd/kfd/topology/nodes/*, class/drm/renderD*/device/mem_info_vram_total)
#   HL27B_TEST_KFD_DEV=<file>   a file that stands in for /dev/kfd
#   HL27B_TEST_NOT_WSL=1        skip the WSL2 check (Docker Desktop's containers run on its WSL2 kernel)
set -u
INSTALL_DIR="$HOME/hermes-local-27b"; PROFILE=local-27b; YES=0; FAM=""; REUSE_FROM=""; PORT_BASE=18093
NO_THEME=0; NO_SMOKE=0
while [ $# -gt 0 ]; do
  case "$1" in
    --install-dir) INSTALL_DIR="$2"; shift 2 ;;
    --profile) PROFILE="$2"; shift 2 ;;
    --yes|-y) YES=1; shift ;;
    --amd-family) FAM="$2"; shift 2 ;;
    --reuse-from) REUSE_FROM="$2"; shift 2 ;;
    --port-base) PORT_BASE="$2"; shift 2 ;;
    --no-theme) NO_THEME=1; shift ;;
    --no-smoke-test) NO_SMOKE=1; shift ;;
    *) echo "unknown argument: $1"; exit 2 ;;
  esac
done
case "$FAM" in ""|rdna3|rdna4) ;; *) echo "--amd-family must be rdna3 or rdna4"; exit 2 ;; esac
REPO="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/.." && pwd)"
HERMES_HOME="${HERMES_HOME:-$HOME/.hermes}"
if [ "$PROFILE" = default ]; then PROFILE_HOME="$HERMES_HOME"; else PROFILE_HOME="$HERMES_HOME/profiles/$PROFILE"; fi
mkdir -p "$INSTALL_DIR/logs" || { echo "cannot create $INSTALL_DIR"; exit 1; }
INSTALL_DIR="$(cd "$INSTALL_DIR" && pwd)"
LOG="$INSTALL_DIR/logs/install-$(date +%Y%m%d-%H%M%S).log"
if [ -t 1 ]; then C_RED=$'\e[31m'; C_GRN=$'\e[32m'; C_YEL=$'\e[33m'; C_CYN=$'\e[36m'; C_OFF=$'\e[0m'; else C_RED=; C_GRN=; C_YEL=; C_CYN=; C_OFF=; fi
say() { local c="${2:-}"; printf '%s%s%s\n' "$c" "$1" "${c:+$C_OFF}"; printf '%s\n' "$1" >> "$LOG"; }
fail() { say "STOP  $1" "$C_RED"; say "Log: $LOG" "$C_RED"; exit 1; }
hermes_logged() { hermes "$@" >> "$LOG" 2>&1; }
need() { command -v "$1" > /dev/null || fail "$1 not found: install it first ($2)"; }

# ── pinned downloads (Hugging Face; the same files as the Windows installer) ─────────────────────────────────────────
VEC_URL='https://huggingface.co/alesha-pro/Qwen3.8-27B-S-mirai-GGUF/resolve/main/Qwen3.8-27B-S-mirai-refusal-direction.gguf'
VEC_SHA='3f3432d09822864e0bcb4aff27f52ef58424fa92734e352a6abe67c2b570d879'
MODEL_URL='https://huggingface.co/CaryPalmer/Kintsugi-27B/resolve/main/Kintsugi-27B-12G.gguf'
MODEL_SHA='0510bae82445dc53dbc7d0d842d8b7e146b8eafce0837e39b157d411e48c8a74'
MMPROJ_URL='https://huggingface.co/ggml-org/Qwen3.8-27B-GGUF/resolve/cc54a8a3955ee1a099011952d0ef2eab24a7eab3/mmproj-Qwen3.8-27B-Q8_0.gguf'
MMPROJ_SHA='2e968a6af97ce35d8971890b257b9b7edabf20ad91450501fa53162a19ee33eb'
# Cary Palmer's AMD Linux bundles (amd-v1.0), pinned by SHA-256 and checked against his sums file
AMD_BASE='https://github.com/professorpalmer/Kintsugi-27B/releases/download/amd-v1.0'
AMD_SUMS="$AMD_BASE/SHA256SUMS-amd-v1.0.txt"
declare -A AMD_NAME=([rdna3]='Kintsugi-27B-amd-v1.0-rdna3-linux-x86_64.tar.gz' [rdna4]='Kintsugi-27B-amd-v1.0-rdna4-linux-x86_64.tar.gz')
declare -A AMD_SHA=([rdna3]='ebaed44124aeff918ffd44601a413bd175280492075d29ec810a0136efbc1ad1' [rdna4]='1eb1f063fe2fa51b08b7f00f7a29cb13e81888bf19328e8ab70950ceacee82d5')
declare -A AMD_GB=([rdna3]='0.35' [rdna4]='0.73')
# Child-safety guard (always installed, for every entry): NVIDIA's Nemotron 3.5 Content Safety (4B) as the judge, run on the CPU by the
# official CPU-only llama.cpp build (the GPU keeps the 27B). See SAFETY.md.
GUARD_MODEL_URL='https://huggingface.co/mradermacher/Nemotron-3.5-Content-Safety-GGUF/resolve/4fcb2495f250aa0dba62d7a3b1a18bc6fb5f002a/Nemotron-3.5-Content-Safety.Q4_K_M.gguf'
GUARD_MODEL_SHA='c8a65e9ef2f8d7a20b0ffe9df6d5cd73767ae0bc9a6953acc8239dd0c929e52d'
GUARD_LLAMA_URL='https://github.com/ggml-org/llama.cpp/releases/download/b13002/llama-b13002-bin-ubuntu-x64.tar.gz'
GUARD_LLAMA_SHA='8d88cbbc5b1b9aa4071163146145c8099e3fb920c9b95dcb8c2efabc1f3a0bbf'

say "hermes-local-27b installer (Linux, AMD Radeon: EXPERIMENTAL, not yet run on a real Linux AMD PC)" "$C_CYN"

# ── 1. checks (before anything is downloaded) ─────────────────────────────────────────────────────────────────────────
[ "$(uname -s)" = Linux ] || fail "this installer is for Linux. On Windows use setup.ps1 (see README.md)."
[ "$(uname -m)" = x86_64 ] || fail "Cary Palmer's AMD bundles are built for x86_64; this computer is $(uname -m)."
SYSFS="${HL27B_TEST_SYSFS:-/sys}"; KFD_DEV="${HL27B_TEST_KFD_DEV:-/dev/kfd}"
if [ "${HL27B_TEST_NOT_WSL:-}" != 1 ] && { [ -e /dev/dxg ] || grep -q -i microsoft /proc/version 2> /dev/null; }; then
  fail "this is WSL2. The AMD engine's ROCm runtime does not run under WSL2: on a Windows PC use the Windows installer (setup.ps1), which supports AMD Radeon cards too."
fi
need curl "for example: sudo apt install curl"
need tar "for example: sudo apt install tar"
need sha256sum "it is part of coreutils"
need python3 "Ubuntu / Debian: sudo apt install python3; Fedora: sudo dnf install python3; Arch / Omarchy: sudo pacman -S python"
# GPUs of the kernel topology (the same source as Cary's launcher): "<gfx id> <MiB of VRAM>" for each GPU node
kfd_gpus() {
  local n v s m tot
  for n in $(ls -d "$SYSFS"/class/kfd/kfd/topology/nodes/* 2> /dev/null | awk -F/ '{ print $NF, $0 }' | sort -n | cut -d' ' -f2-); do
    [ -r "$n/properties" ] || continue
    v="$(awk '$1 == "gfx_target_version" { print $2 }' "$n/properties")"; s="$(awk '$1 == "simd_count" { print $2 }' "$n/properties")"
    m="$(awk '$1 == "drm_render_minor" { print $2 }' "$n/properties")"
    [ "${s:-0}" -gt 0 ] && [ "${v:-0}" -gt 0 ] || continue
    tot=0; [ -n "$m" ] && [ -r "$SYSFS/class/drm/renderD$m/device/mem_info_vram_total" ] && tot=$(( $(cat "$SYSFS/class/drm/renderD$m/device/mem_info_vram_total") / 1048576 ))
    printf 'gfx%d%x%x %d\n' $(( v / 10000 )) $(( (v / 100) % 100 )) $(( v % 100 )) "$tot"
  done
}
GPUS="$(kfd_gpus)"
if [ -z "$GPUS" ]; then
  if command -v nvidia-smi > /dev/null; then fail "NVIDIA card found: this Linux installer supports AMD Radeon cards only for now. On Windows, setup.ps1 supports NVIDIA cards."; fi
  fail "no AMD GPU found (no /sys/class/kfd GPU node): the amdgpu kernel driver is not loaded, or there is no AMD card. Kintsugi on AMD needs a Radeon RX 7000 / RX 9000 card with 16 GB or more."
fi
# the card: a supported discrete one with the most VRAM (integrated Radeon graphics have other gfx ids and are left out)
BEST=""; BEST_MIB=0; FOUND=""
while read -r arch mib; do
  FOUND="$FOUND${FOUND:+, }$arch ($mib MiB)"
  case "$arch" in
    gfx1100|gfx1101|gfx1200|gfx1201) if [ -z "$BEST" ] || [ "$mib" -gt "$BEST_MIB" ]; then BEST=$arch; BEST_MIB=$mib; fi ;;
  esac
done <<< "$GPUS"
[ -n "$BEST" ] || fail "no card Cary Palmer's AMD builds support. Found: $FOUND. Supported: RDNA3 (gfx1100 / gfx1101: RX 7900 XTX / XT / GRE, RX 7800 XT, Radeon PRO W7900 / W7800 / W7700) and RDNA4 (gfx1200 / gfx1201: RX 9070 XT / 9070, RX 9060 XT 16 GB, Radeon AI PRO R9700)."
case "$BEST" in gfx110?) CARD_FAM=rdna3 ;; *) CARD_FAM=rdna4 ;; esac
[ -n "$FAM" ] || FAM=$CARD_FAM
if [ "$BEST_MIB" -gt 0 ] && [ "$BEST_MIB" -lt 15000 ]; then fail "Kintsugi on AMD needs a card with 16 GB or more (the whole chat memory stays on the card); this card has $BEST_MIB MiB."; fi
if [ ! -r "$KFD_DEV" ] || [ ! -w "$KFD_DEV" ]; then
  fail "this user cannot open /dev/kfd. Add it to the render and video groups, then log out and in again: sudo usermod -aG render,video $USER"
fi
GLIBC="$(getconf GNU_LIBC_VERSION 2> /dev/null | awk '{ print $2 }')"
GL_MIN="${GLIBC#2.}"; GL_MIN="${GL_MIN%%.*}"
case "$GLIBC" in 2.*) [ "${GL_MIN:-0}" -ge 38 ] 2> /dev/null || fail "Cary's AMD engine needs glibc 2.38 or newer (Ubuntu 24.04, Fedora 39 or newer); this system has $GLIBC." ;; esac
command -v hermes > /dev/null || { [ -x "$HOME/.local/bin/hermes" ] && export PATH="$HOME/.local/bin:$PATH"; }
command -v hermes > /dev/null || fail "Hermes was not found (no hermes command). Install it first: curl -fsSL https://hermes-agent.nousresearch.com/install.sh | bash   then open a new terminal and run this again."
HV="$(hermes --version 2> /dev/null | head -1)"
[ -n "$HV" ] || fail "hermes --version gave nothing: check the Hermes install."
MINOR="$(echo "$HV" | sed -n -E 's/.*v0\.([0-9]+)\..*/\1/p')"
[ -n "$MINOR" ] && [ "$MINOR" -lt 23 ] && fail "Hermes 0.23 or newer is required (update Hermes first: hermes update)."
FREE_GB=$(( $(df -Pk "$INSTALL_DIR" | awk 'NR == 2 { print $4 }') / 1048576 ))
# 15 GB for a first install; a run again (upgrade, or after a failed test) with the 11 GB model already here needs ~4
NEED_GB=15; [ -s "$INSTALL_DIR/kintsugi/models/Kintsugi-27B-12G.gguf" ] && NEED_GB=4
[ "$FREE_GB" -ge "$NEED_GB" ] || fail "At least $NEED_GB GB free is needed in $INSTALL_DIR; $FREE_GB GB free."
MEMLOCK="$(ulimit -l 2> /dev/null)"

say "  install folder : $INSTALL_DIR"
say "  Hermes profile : $PROFILE  ($PROFILE_HOME)"
say "  Hermes         : $HV"
say "  GPU            : $BEST, $BEST_MIB MiB ($FAM). GPUs found: $FOUND"
say "  models         : Kintsugi (Mirai's engine is CUDA-only). Downloads up to ~$(python3 -c "print(round(10.55 + 0.63 + 0.001 + 2.51 + ${AMD_GB[$FAM]}, 1))") GB"
say "  AMD support on Linux is EXPERIMENTAL: not yet run on a real Linux AMD PC. Please report how it went (tests/amd_report.sh)." "$C_YEL"
if [ $YES = 0 ]; then
  # no terminal (run by a script or an agent): stop with an error, so nobody mistakes "nothing installed" for success
  { : < /dev/tty; } 2> /dev/null || fail "there is no terminal to answer \"Continue?\", so nothing was installed. To install without the question, add --yes (with the setup line: ... | bash -s -- --yes)."
  ANS=""; { read -r -p "Continue? (y/n) " ANS < /dev/tty; } 2> /dev/null   # piped from curl: the answer comes from the terminal
  case "$ANS" in y|Y|yes|Yes) ;; *) say "Nothing installed."; exit 0 ;; esac
fi

# ── 2. Cary's AMD bundle, then his launcher's dry run on this PC (before the 11 GB model download) ────────────────────
sha() { sha256sum "$1" | awk '{ print $1 }'; }
reuse() {   # reuse <file name> <sha> <destination>: a verified copy from --reuse-from (hard link, else copy)
  [ -n "$REUSE_FROM" ] || return 1
  local c; c="$(find "$REUSE_FROM" -type f -name "$1" 2> /dev/null | head -1)"
  [ -n "$c" ] && [ "$(sha "$c")" = "$2" ] || return 1
  ln -f "$c" "$3" 2> /dev/null || cp -f "$c" "$3"
}
get_verified() {   # get_verified <url> <sha> <path relative to the install folder>
  local full="$INSTALL_DIR/$3"
  mkdir -p "$(dirname "$full")"
  if [ -f "$full" ] && [ "$(sha "$full")" = "$2" ]; then say "ok    $3 (already here)" "$C_GRN"; return; fi
  if reuse "$(basename "$full")" "$2" "$full"; then say "ok    $3 (reused from $REUSE_FROM)" "$C_GRN"; return; fi
  say "get   $3"
  curl -L --fail --progress-bar --retry 5 --retry-delay 5 -C - -o "$full" "$1" || fail "download failed: $1"
  if [ "$(sha "$full")" != "$2" ]; then mv -f "$full" "$full.bad"; fail "checksum mismatch for $3 (kept as .bad)"; fi
  say "ok    $3 (verified)" "$C_GRN"
}
install_bundle() {   # install_bundle <family>: into kintsugi/amd-<family>/Kintsugi-27B
  local f=$1 dir="$INSTALL_DIR/kintsugi/amd-$1" tgz="$INSTALL_DIR/kintsugi/${AMD_NAME[$1]}" sums="$INSTALL_DIR/kintsugi/SHA256SUMS-amd-v1.0.txt" listed
  if [ -x "$dir/Kintsugi-27B/bin/llama-server" ]; then say "ok    Kintsugi AMD engine ($f, already here)" "$C_GRN"; return; fi
  mkdir -p "$INSTALL_DIR/kintsugi"
  curl -L --fail -s -S -o "$sums" "$AMD_SUMS" || fail "download failed: $AMD_SUMS"
  listed="$(grep -F "${AMD_NAME[$f]}" "$sums" | awk '{ print tolower($1) }' | head -1)"
  [ "$listed" = "${AMD_SHA[$f]}" ] || fail "Cary's SHA256SUMS-amd-v1.0.txt lists '$listed' for ${AMD_NAME[$f]}, this installer expects ${AMD_SHA[$f]}. Nothing installed from it."
  if ! { [ -f "$tgz" ] && [ "$(sha "$tgz")" = "${AMD_SHA[$f]}" ]; } && ! reuse "${AMD_NAME[$f]}" "${AMD_SHA[$f]}" "$tgz"; then
    say "get   ${AMD_NAME[$f]} (${AMD_GB[$f]} GB)"
    curl -L --fail --progress-bar --retry 5 -C - -o "$tgz" "$AMD_BASE/${AMD_NAME[$f]}" || fail "download failed: ${AMD_NAME[$f]}"
  fi
  if [ "$(sha "$tgz")" != "${AMD_SHA[$f]}" ]; then mv -f "$tgz" "$tgz.bad"; fail "checksum mismatch for ${AMD_NAME[$f]} (kept as .bad)"; fi
  say "ok    ${AMD_NAME[$f]} (verified against SHA256SUMS-amd-v1.0.txt)" "$C_GRN"
  mkdir -p "$dir" && tar -xzf "$tgz" -C "$dir" || fail "could not unpack ${AMD_NAME[$f]}"
  [ -x "$dir/Kintsugi-27B/bin/llama-server" ] || fail "the AMD bundle did not unpack to $dir/Kintsugi-27B"
}
DRY_OUT=""; DRY_CODE=0
dry_run() {   # dry_run <family> <vision> <model file>: Cary's start-server.sh --dry-run (it starts nothing)
  DRY_OUT="$(KINTSUGI_MODEL="$3" KINTSUGI_MMPROJ="$INSTALL_DIR/kintsugi/models/mmproj-Qwen3.8-27B-Q8_0.gguf" KINTSUGI_LAYER=0 \
    KINTSUGI_VISION="$2" "$INSTALL_DIR/kintsugi/amd-$1/Kintsugi-27B/start-server.sh" --dry-run 2>&1)"; DRY_CODE=$?
  printf '%s\n' "$DRY_OUT" | sed "s/^/dry run ($1, vision $2): /" >> "$LOG"
}
dry_stop() { fail "Cary's AMD launcher (dry run) stopped:"$'\n'"  $(printf '%s\n' "$DRY_OUT" | grep -v '^args' | grep . | head -6 | sed '2,$s/^/  /')"; }
install_bundle "$FAM"
# The system and card check, with a stand-in for the model (the launcher only checks that the file is there; this
# empty file stays, and is used again by the next run)
STANDIN="$INSTALL_DIR/kintsugi/.dryrun-standin.gguf"; : > "$STANDIN"
dry_run "$FAM" off "$STANDIN"
if [ $DRY_CODE != 0 ] && printf '%s' "$DRY_OUT" | grep -q -E 'needs the RDNA[34] bundle'; then
  FAM="$(printf '%s' "$DRY_OUT" | grep -o -E 'needs the RDNA[34] bundle' | head -1 | grep -o -E 'RDNA[34]' | tr 'A-Z' 'a-z')"
  say "note  Cary's launcher says this card needs the $FAM bundle: getting that one" "$C_YEL"
  install_bundle "$FAM"; dry_run "$FAM" off "$STANDIN"
fi
[ $DRY_CODE = 0 ] || dry_stop
say "ok    $(printf '%s\n' "$DRY_OUT" | grep '^card ' | head -1)" "$C_GRN"

# ── 3. models ─────────────────────────────────────────────────────────────────────────────────────────────────────────
get_verified "$MODEL_URL" "$MODEL_SHA" kintsugi/models/Kintsugi-27B-12G.gguf
get_verified "$MMPROJ_URL" "$MMPROJ_SHA" kintsugi/models/mmproj-Qwen3.8-27B-Q8_0.gguf
get_verified "$VEC_URL" "$VEC_SHA" models/Qwen3.8-27B-S-mirai-refusal-direction.gguf
get_verified "$GUARD_MODEL_URL" "$GUARD_MODEL_SHA" guard/models/Nemotron-3.5-Content-Safety.Q4_K_M.gguf
get_verified "$GUARD_LLAMA_URL" "$GUARD_LLAMA_SHA" guard/llama-b13002-bin-ubuntu-x64.tar.gz
# the guard's judge engine: the CPU-only llama.cpp build, unpacked into guard/bin (again when the pinned build changes)
if [ ! -x "$INSTALL_DIR/guard/bin/llama-server" ] || [ ! -f "$INSTALL_DIR/guard/bin/b13002.txt" ]; then
  [ -d "$INSTALL_DIR/guard/bin" ] && mv "$INSTALL_DIR/guard/bin" "$INSTALL_DIR/guard/bin-old-$(date +%Y%m%d-%H%M%S)"
  mkdir -p "$INSTALL_DIR/guard/bin"
  tar -xzf "$INSTALL_DIR/guard/llama-b13002-bin-ubuntu-x64.tar.gz" -C "$INSTALL_DIR/guard/bin" --strip-components=1 \
    || fail "could not unpack the guard's llama.cpp build"
  echo 'llama.cpp b13002, ubuntu-x64 CPU (child-safety guard judge)' > "$INSTALL_DIR/guard/bin/b13002.txt"
fi
say "ok    child-safety guard (Nemotron 3.5 Content Safety on the CPU)" "$C_GRN"

# The chat window that fits now, with vision (on the CPU when the card has no room for the encoder)
dry_run "$FAM" auto "$INSTALL_DIR/kintsugi/models/Kintsugi-27B-12G.gguf"
if [ $DRY_CODE != 0 ] && printf '%s' "$DRY_OUT" | grep -q -E 'only [0-9]+ tokens of K/V fit'; then
  SAVED="$DRY_OUT"; dry_run "$FAM" cpu "$INSTALL_DIR/kintsugi/models/Kintsugi-27B-12G.gguf"
  if [ $DRY_CODE = 0 ]; then say "note  little free video memory now: the vision encoder will run on the CPU when the card has no room for it" "$C_YEL"; else DRY_OUT="$SAVED"; DRY_CODE=1; fi
fi
[ $DRY_CODE = 0 ] || dry_stop
KVLINE="$(printf '%s\n' "$DRY_OUT" | grep -E '^kv +(q8_0|q4_0), window [0-9]+ tokens' | head -1)"
[ -n "$KVLINE" ] || fail "could not read the chat window from the AMD launcher's dry run (see the log)"
CTX="$(echo "$KVLINE" | sed -n -E 's/^kv +(q8_0|q4_0), window ([0-9]+) tokens.*/\2/p')"
say "ok    chat window $CTX tokens ($(echo "$KVLINE" | awk '{ print $2 }' | tr -d ,) cache), all on the card. Close other programs that use the card before chatting for the most room." "$C_GRN"

# ── 4. launch settings + key ──────────────────────────────────────────────────────────────────────────────────────────
# Kintsugi: config/kintsugi-amd-launch.json (Cary's AMD launcher's settings) with this family's Linux bundle; the plugin
# sizes it at every start. Mirai: written with "unsupported", so the plugin leaves it out of the picker.
python3 - "$REPO" "$INSTALL_DIR" "$FAM" "$PORT_BASE" "$CTX" << 'PY' || fail "could not write the launch settings"
import json, sys
repo, root, fam, base, ctx = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]), int(sys.argv[5])
raw = open(f"{repo}/config/kintsugi-amd-launch.json", encoding="utf-8").read()
raw = raw.replace("{root}/kintsugi/amd/", f"{{root}}/kintsugi/amd-{fam}/").replace("/bin/llama-server.exe", "/bin/llama-server")
k = json.loads(raw)
k["port"] = base + 1
k["engine_port"] = base + 3      # llama-server; Hermes talks to the child-safety guard on "port" (plugin guard.py)
k["vram_plan"] = {"engine": "kintsugi-amd", "ctx": ctx, "vision": "auto"}
m = json.load(open(f"{repo}/config/mirai-launch.json", encoding="utf-8"))
m["port"] = base
m["engine_port"] = base + 2
m["unsupported"] = "Mirai needs an NVIDIA card (its engine is CUDA-only). On this AMD card, use Kintsugi (local)."
for name, j in (("kintsugi-launch.json", k), ("mirai-launch.json", m)):
    with open(f"{root}/{name}", "w", encoding="utf-8") as f:
        json.dump(j, f, indent=2)
PY
KEY_FILE="$INSTALL_DIR/state/api-key.txt"
mkdir -p "$INSTALL_DIR/state"
[ -s "$KEY_FILE" ] || { (umask 077; head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n' > "$KEY_FILE"); }
KEY="$(tr -d '\r\n' < "$KEY_FILE")"

# ── 5. Hermes profile + plugin ────────────────────────────────────────────────────────────────────────────────────────
if [ ! -f "$PROFILE_HOME/profile.yaml" ] && [ ! -f "$PROFILE_HOME/config.yaml" ]; then
  say "create Hermes profile $PROFILE"
  hermes_logged profile create "$PROFILE" --no-credentials --description 'Local 27B models (Kintsugi), plain and uncensored'
fi
[ -d "$PROFILE_HOME" ] || fail "could not create Hermes profile $PROFILE"
BACKUP="$PROFILE_HOME/backups/before-local-27b-$(date +%Y%m%d-%H%M%S)"
mkdir -p "$BACKUP"
[ -f "$PROFILE_HOME/config.yaml" ] && cp -p "$PROFILE_HOME/config.yaml" "$BACKUP/"
[ -f "$PROFILE_HOME/.env" ] && cp -p "$PROFILE_HOME/.env" "$BACKUP/"
# The default is the plain entry (no refusal vector); the "(local, uncensored)" entry is one pick away in the picker.
for kv in "model.provider kintsugi-plain" "model.default kintsugi-vision" "model.context_length $CTX" \
          "auxiliary.compression.timeout 900" "auxiliary.vision.timeout 300" "auxiliary.approval.timeout 180"; do
  hermes_logged -p "$PROFILE" config set ${kv% *} ${kv#* }
done
ENV_FILE="$PROFILE_HOME/.env"
{ [ -f "$ENV_FILE" ] && grep -v '^MIRAI_LOCAL_API_KEY=' "$ENV_FILE"; echo "MIRAI_LOCAL_API_KEY=$KEY"; } > "$ENV_FILE.new" && mv -f "$ENV_FILE.new" "$ENV_FILE"
chmod 600 "$ENV_FILE" 2> /dev/null
PLUGIN_DIR="$PROFILE_HOME/plugins/model-providers/local-27b"
UPGRADE=0
if [ -d "$PLUGIN_DIR" ]; then UPGRADE=1; mv "$PLUGIN_DIR" "$BACKUP/plugin-local-27b"; fi
mkdir -p "$PLUGIN_DIR"
# (without Python's __pycache__, in case the repo copy has been used)
( cd "$REPO/plugin/local-27b" && tar --exclude=__pycache__ -cf - . ) | ( cd "$PLUGIN_DIR" && tar -xf - ) \
  && [ -f "$PLUGIN_DIR/__init__.py" ] || fail "could not copy the plugin to $PLUGIN_DIR"
printf '%s' "$INSTALL_DIR" > "$PLUGIN_DIR/root.txt"
say "ok    plugin installed ($PLUGIN_DIR)" "$C_GRN"

# Reachability: the main gateway must serve this profile, or the profile needs its own (standalone) gateway. Hermes
# loads plugin code once per process: an UPGRADE restarts the gateway that holds the old code. A new profile needs no
# restart: the main gateway picks it up on its next rescan (<= 30 s).
if [ $UPGRADE = 1 ]; then
  if hermes -p "$PROFILE" gateway status 2>&1 | grep -q multiplexer; then hermes_logged gateway restart; else hermes_logged -p "$PROFILE" gateway stop; fi
fi
SERVED=0
for i in $(seq 1 12); do
  sleep 5
  if hermes -p "$PROFILE" gateway status 2>&1 | grep -q 'running via the default-profile multiplexer'; then SERVED=1; break; fi
done
if [ $SERVED = 1 ]; then say "ok    profile served by the main Hermes gateway" "$C_GRN"
else
  say "note  the main Hermes gateway does not serve this profile; using the standalone shim" "$C_YEL"
  hermes_logged -p "$PROFILE" config set gateway.standalone true --force
fi

# ── 6. theme (optional) ───────────────────────────────────────────────────────────────────────────────────────────────
if [ $NO_THEME = 0 ]; then
  python3 - "$REPO" "$HERMES_HOME" "$PROFILE" << 'PY' && cp -f "$REPO/theme/glacier.yaml" "$PROFILE_HOME/skins/glacier.yaml" 2> /dev/null \
    && say "ok    Glacier theme (applied once to $PROFILE)" "$C_GRN" || say "note  the Glacier theme was not installed (optional)" "$C_YEL"
import os, re, sys
repo, home, profile = sys.argv[1:4]
tp = os.path.join(home, "desktop-plugins", "glacier-theme", "plugin.js")
js = open(os.path.join(repo, "theme", "glacier-theme", "plugin.js"), encoding="utf-8").read()
have = []
if os.path.exists(tp):
    m = re.search(r"AUTO_APPLY_PROFILES = \[([^\]]*)\]", open(tp, encoding="utf-8").read())
    have = re.findall(r"'([^']+)'", m.group(1)) if m else []
names = ", ".join(f"'{p}'" for p in dict.fromkeys(have + [profile]))
js = re.sub(r"AUTO_APPLY_PROFILES = \[[^\]]*\]", lambda _: f"AUTO_APPLY_PROFILES = [{names}]", js)
os.makedirs(os.path.dirname(tp), exist_ok=True)
open(tp, "w", encoding="utf-8").write(js)
os.makedirs(os.path.join(home, "profiles", profile, "skins") if profile != "default" else os.path.join(home, "skins"), exist_ok=True)
PY
fi

# ── 7. smoke test ─────────────────────────────────────────────────────────────────────────────────────────────────────
PASS=1
if [ $NO_SMOKE = 0 ]; then
  # Each switch between entries restarts the model (15-60 s): the uncensored test also proves the vector loads.
  for t in "Kintsugi (local)|kintsugi-plain|kintsugi-vision" "Kintsugi (local, uncensored)|kintsugi-local|kintsugi-uncensored-vision"; do
    IFS='|' read -r label prov model <<< "$t"
    T0=$(date +%s)
    OUT="$(hermes -p "$PROFILE" --provider "$prov" -m "$model" -z 'Answer with only the number: what is 17 times 23?' 2>&1)"
    LAST="$(printf '%s\n' "$OUT" | grep . | tail -1)"
    if printf '%s' "$OUT" | grep -q 391; then say "$(printf 'PASS  %-28s %s (%ss)' "$label" "$LAST" $(( $(date +%s) - T0 )))" "$C_GRN"
    else PASS=0; say "$(printf 'FAIL  %-28s %s (%ss)' "$label" "$LAST" $(( $(date +%s) - T0 )))" "$C_RED"; fi
  done
  # the guard answers on the public port and its judge is loaded
  GH="$(curl -s --max-time 10 "http://127.0.0.1:$((PORT_BASE + 1))/guard/health" || true)"
  if printf '%s' "$GH" | grep -q '"judge": *"ready"'; then say "$(printf 'PASS  %-28s on, judge ready' 'child-safety guard')" "$C_GRN"
  else PASS=0; say "$(printf 'FAIL  %-28s %s' 'child-safety guard' "${GH:-not answering}")" "$C_RED"; fi
fi
say ""
if [ $PASS = 1 ]; then
  say "Done. Start Hermes (hermes desktop, or hermes -p $PROFILE in a terminal), pick the profile and choose a model:" "$C_CYN"
  say "  Kintsugi (local): the model as published" "$C_CYN"
  say "  Kintsugi (local, uncensored): the same model with alesha-pro's refusal vector (see SAFETY.md)" "$C_CYN"
else
  say "Installed, but a test chat failed: see $LOG and $INSTALL_DIR/logs/" "$C_RED"
fi
if [ "$MEMLOCK" != unlimited ]; then
  say "note  this terminal's locked-memory limit is ${MEMLOCK:-unknown} KiB (ulimit -l), not unlimited. If Hermes has the same limit, context checkpoints are off: an edited conversation is then read again from the start. The plan line in $INSTALL_DIR/logs/kintsugi-server.log says which (checkpoints on / OFF). To turn them on, see docs/OTHER-GPUS.md (Linux): set the limit to unlimited and RESTART the computer (a new login is not enough on a systemd desktop)." "$C_YEL"
fi
say "AMD on Linux is EXPERIMENTAL and this is one of its first runs. Please send a report, it takes a minute:" "$C_YEL"
say "  bash \"$REPO/tests/amd_report.sh\" --install-dir \"$INSTALL_DIR\" --profile $PROFILE" "$C_YEL"
say "Log: $LOG"
