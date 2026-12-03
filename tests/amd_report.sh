#!/usr/bin/env bash
# AMD test report for hermes-local-27b on Linux (AMD on Linux is EXPERIMENTAL: these reports are how it gets tested).
#
#   bash tests/amd_report.sh [--install-dir DIR] [--profile local-27b] [--no-chat]
#
# What it does (about 2-5 minutes; it changes nothing):
#   1. Lists the system (kernel, distribution, glibc), the AMD GPUs of the kernel topology, the render / video groups
#      and the locked-memory limit (ulimit -l: context checkpoints are on only when it is unlimited).
#   2. Runs Cary Palmer's AMD launcher in dry-run mode (it starts nothing): the card it picks and the window that fits now.
#   3. One test chat with "Kintsugi (local)" and one with "Kintsugi (local, uncensored)" (skip with --no-chat), the
#      server's speed, and the plugin's plan line and any GPU errors from the server log.
#   4. Prints the report, saves it in <install folder>/logs/, copies it to the clipboard when it can (wl-copy, xclip,
#      xsel) and prints the address of a new GitHub issue with the AMD test template: paste it there.
# The report has no user name, computer name or folder path (they are replaced by placeholders).
set -u
INSTALL_DIR="$HOME/hermes-local-27b"; PROFILE=local-27b; NO_CHAT=0
while [ $# -gt 0 ]; do
  case "$1" in
    --install-dir) INSTALL_DIR="$2"; shift 2 ;;
    --profile) PROFILE="$2"; shift 2 ;;
    --no-chat) NO_CHAT=1; shift ;;
    *) echo "unknown argument: $1"; exit 2 ;;
  esac
done
REPO="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/.." && pwd)"
command -v hermes > /dev/null || { [ -x "$HOME/.local/bin/hermes" ] && export PATH="$HOME/.local/bin:$PATH"; }
LINES=()
add() { LINES+=("$1"); }          # printed once at the end, after the user name, computer name and paths are removed
say() { printf '  %s\n' "$1" >&2; }
say 'Collecting the report (it changes nothing)...'

add '==== hermes-local-27b AMD test report (Linux) ===='
add "date      $(date '+%Y-%m-%d %H:%M')"
add "system    kernel $(uname -r); $(sed -n 's/^PRETTY_NAME=//p' /etc/os-release 2> /dev/null | tr -d '"'); glibc $(getconf GNU_LIBC_VERSION 2> /dev/null | awk '{ print $2 }')"
for n in $(ls -d /sys/class/kfd/kfd/topology/nodes/* 2> /dev/null | sort -t/ -k8 -n); do
  v="$(awk '$1 == "gfx_target_version" { print $2 }' "$n/properties" 2> /dev/null)"; s="$(awk '$1 == "simd_count" { print $2 }' "$n/properties" 2> /dev/null)"
  m="$(awk '$1 == "drm_render_minor" { print $2 }' "$n/properties" 2> /dev/null)"
  [ "${s:-0}" -gt 0 ] && [ "${v:-0}" -gt 0 ] || continue
  d="/sys/class/drm/renderD$m/device"; tot="?"; used="?"; disp="none"; pci="?"
  [ -r "$d/mem_info_vram_total" ] && tot=$(( $(cat "$d/mem_info_vram_total") / 1048576 ))
  [ -r "$d/mem_info_vram_used" ] && used=$(( $(cat "$d/mem_info_vram_used") / 1048576 ))
  [ -r "$d/device" ] && pci="$(cat "$d/vendor" 2> /dev/null | sed 's/0x//'):$(sed 's/0x//' "$d/device")"
  for c in "$d"/drm/card*/card*-*/status; do [ -r "$c" ] && [ "$(cat "$c")" = connected ] && disp="${c%/status}" && disp="${disp##*/}"; done
  add "$(printf 'gpu       gfx%d%x%x | %s MiB, %s used | PCI %s | display %s' $(( v / 10000 )) $(( (v / 100) % 100 )) $(( v % 100 )) "$tot" "$used" "$pci" "$disp")"
done
add "driver    amdgpu $([ -d /sys/module/amdgpu ] && echo loaded || echo 'NOT loaded'); /dev/kfd $([ -e /dev/kfd ] && echo yes || echo no), access $([ -r /dev/kfd ] && [ -w /dev/kfd ] && echo yes || echo no); groups render $(id -nG | grep -qw render && echo yes || echo no), video $(id -nG | grep -qw video && echo yes || echo no)"
add "memlock   ulimit -l $(ulimit -l) in this shell (context checkpoints need unlimited)"
add "ram       $(awk '/MemTotal/ { printf "%d GB", $2 / 1048576 + 0.5 }' /proc/meminfo)"
add "hermes    $(hermes --version 2> /dev/null | head -1)"
VER="$(sed -n "s/^ *local RELEASE='\(.*\)'.*/\1/p" "$REPO/setup.sh" 2> /dev/null)"
add "installer ${VER:-?} ($(basename "$REPO"))"

LAUNCH="$INSTALL_DIR/kintsugi-launch.json"
if [ ! -f "$LAUNCH" ]; then
  add "STOP      no kintsugi-launch.json in the install folder: run the installer first (or pass --install-dir)"
else
  # tab-separated: the install folder may have spaces in it
  BIN=""; PORT=""; PLAN=""
  IFS=$'\t' read -r BIN PORT PLAN < <(python3 - "$LAUNCH" "$INSTALL_DIR" 2> /dev/null << 'PY'
import json, sys
j = json.load(open(sys.argv[1], encoding="utf-8"))
print(j["binary"].replace("{root}", sys.argv[2]), j["port"], json.dumps(j.get("vram_plan"), separators=(",", ":")), sep="\t")
PY
)
  BUNDLE="$(dirname "$(dirname "${BIN:-/nonexistent/bin/x}")")"
fi
if [ -f "$LAUNCH" ] && { [ -z "$BIN" ] || [ ! -f "$BUNDLE/start-server.sh" ]; }; then
  add "STOP      kintsugi-launch.json could not be read, or its engine folder has no start-server.sh: run the installer again"
elif [ -f "$LAUNCH" ]; then
  add "plan      $PLAN"
  while IFS= read -r l; do add "bundle    $l"; done < <(grep -E '^(release|family|targets|engine|rocm) ' "$BUNDLE/BUILD.txt" 2> /dev/null)
  if [ -f "$BUNDLE/autotune.txt" ]; then add "autotune  $(grep = "$BUNDLE/autotune.txt" | tr '\n' ' ')"; else add 'autotune  none (the baked set of the family)'; fi
  say "Cary's launcher, dry run (it starts nothing)..."
  # Cary's launcher, dry run: the card and the window it would pick now
  while IFS= read -r l; do add "dryrun    $l"; done < <(KINTSUGI_MODEL="$INSTALL_DIR/kintsugi/models/Kintsugi-27B-12G.gguf" \
      KINTSUGI_MMPROJ="$INSTALL_DIR/kintsugi/models/mmproj-Qwen3.8-27B-Q8_0.gguf" KINTSUGI_LAYER=0 \
      "$BUNDLE/start-server.sh" --dry-run 2>&1 | grep -v '^args')
  if [ $NO_CHAT = 0 ]; then
    say 'Two test chats and a speed test (the first can take a few minutes while the model loads)...'
    for t in "Kintsugi (local)|kintsugi-plain|kintsugi-vision" "Kintsugi (local, uncensored)|kintsugi-local|kintsugi-uncensored-vision"; do
      IFS='|' read -r label prov model <<< "$t"
      T0=$(date +%s)
      OUT="$(hermes -p "$PROFILE" --provider "$prov" -m "$model" -z 'Answer with only the number: what is 17 times 23?' 2>&1)"
      add "$(printf 'chat      %-5s %-28s %ss  %s' "$(printf '%s' "$OUT" | grep -q 391 && echo PASS || echo FAIL)" "$label" $(( $(date +%s) - T0 )) "$(printf '%s\n' "$OUT" | grep . | tail -1)")"
    done
    add "speed     $(python3 "$REPO/tests/speed_test.py" --url "http://127.0.0.1:$PORT" --label kintsugi-amd-linux --key-file "$INSTALL_DIR/state/api-key.txt" 2>&1 | tail -1)"
  fi
fi
SLOG="$INSTALL_DIR/logs/kintsugi-server.log"
if [ -f "$SLOG" ]; then
  add "server    $(tail -n 4000 "$SLOG" | grep '^vram plan:' | tail -1)"
  while IFS= read -r l; do add "error     $l"; done < <(tail -n 4000 "$SLOG" | grep -i -E 'out of memory|hipError|ROCm error|HSA_STATUS|invalid device function|NO_DEVICE_CODE|failed to|exception|Memory access fault' | tail -8)
  while IFS= read -r l; do add "vector    $l"; done < <(tail -n 4000 "$SLOG" | grep -v '^=== ' | grep -i -E 'control.vector|cvec|loaded .*vector' | tail -2)
  while IFS= read -r l; do add "ckpt      $l"; done < <(tail -n 4000 "$SLOG" | grep -v '^=== ' | grep -i -E 'checkpoint' | tail -2)
else
  add 'server    no server log yet'
fi
add '==== end of report ===='

# no user name, computer name or folder paths
# Folders are replaced as plain text (no pattern characters); the computer and user name as whole words, and only
# when 3+ characters long, so a short name does not rewrite ordinary words in the report.
TEXT="$(printf '%s\n' "${LINES[@]}" | python3 -c '
import re, sys
text, (inst, home, host, user) = sys.stdin.read(), sys.argv[1:5]
for path, rep in ((inst, "<install>"), (home, "~")):
    if path:
        text = text.replace(path, rep)
for name, rep in ((host, "<pc>"), (user, "<user>")):
    if len(name) >= 3:
        text = re.sub(r"(?<![\w.-])" + re.escape(name) + r"(?![\w-])", rep, text)
sys.stdout.write(text)' "$INSTALL_DIR" "$HOME" "$(hostname 2> /dev/null)" "${USER:-$(id -un)}")"
FILE="$INSTALL_DIR/logs/amd-report-$(date +%Y%m%d-%H%M%S).txt"
mkdir -p "$(dirname "$FILE")" && printf '%s\n' "$TEXT" > "$FILE"
CLIP="not copied (copy it from the file)"
for c in "wl-copy" "xclip -selection clipboard" "xsel --clipboard --input"; do
  command -v "${c%% *}" > /dev/null && printf '%s\n' "$TEXT" | $c 2> /dev/null && { CLIP="copied to the clipboard"; break; }
done
printf '%s\n' "$TEXT"
echo
echo "Saved: $FILE ($CLIP)."
echo 'Please paste it into a new issue: https://github.com/HoboStank/hermes-local-27b/issues/new?template=amd-test.md'
