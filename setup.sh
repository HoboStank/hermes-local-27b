#!/usr/bin/env bash
# One-line setup for hermes-local-27b on Linux with an AMD Radeon card (EXPERIMENTAL: not yet run on a real Linux AMD PC).
# Paste this into a terminal:
#
#     curl -fsSL https://raw.githubusercontent.com/HoboStank/hermes-local-27b/main/setup.sh | bash
#
# It checks for Hermes, downloads this repo AT A FIXED RELEASE ($RELEASE below, not the moving main branch) into
# ~/hermes-local-27b/installer and runs install/install.sh from it (which checks the PC with Cary Palmer's own
# launcher and asks before downloading anything big). Nothing outside that folder and the Hermes profile it creates
# is changed. A pinned copy of this line uses the same tag in the address:
#     curl -fsSL https://raw.githubusercontent.com/HoboStank/hermes-local-27b/v1.2.0/setup.sh | bash
# Testing a branch: HL27B_REF=branch-name first.  Releasing: set RELEASE (and $release in setup.ps1) to the new tag,
# commit, then tag.
# Everything is in main(), run on the last line: a download cut short runs nothing.
main() {
  set -u
  local RELEASE='v1.2.0'
  local REF="${HL27B_REF:-$RELEASE}"
  local ROOT="$HOME/hermes-local-27b" DIR TMP SRC
  DIR="$ROOT/installer"
  echo
  echo '  hermes-local-27b setup (Linux, AMD Radeon): Kintsugi 27B with vision, plain and uncensored, inside Hermes'
  echo
  if ! command -v hermes > /dev/null && [ ! -x "$HOME/.local/bin/hermes" ]; then
    echo '  Hermes is needed first, and it was not found on this PC. Install it with:'
    echo '      curl -fsSL https://hermes-agent.nousresearch.com/install.sh | bash'
    echo '  then open a new terminal and paste the setup line again.'
    return 1
  fi
  for c in curl tar; do command -v "$c" > /dev/null || { echo "  $c not found: install it first."; return 1; }; done
  mkdir -p "$ROOT" || return 1
  echo "  Downloading the installer ($REF)..."
  # archive/<ref>.tar.gz serves a tag or a branch
  curl -L --fail -s -S -o "$ROOT/installer.tar.gz" "https://github.com/HoboStank/hermes-local-27b/archive/$REF.tar.gz" \
    || { echo '  Download failed. Check the internet connection and try again.'; return 1; }
  TMP="$ROOT/installer-$(date +%Y%m%d%H%M%S)"
  mkdir -p "$TMP" && tar -xzf "$ROOT/installer.tar.gz" -C "$TMP" || { echo '  Could not unpack the installer.'; return 1; }
  SRC="$(find "$TMP" -mindepth 1 -maxdepth 1 -type d | head -1)"
  # Keep the previous copy instead of deleting it (renamed with its date).
  if [ -e "$DIR" ]; then
    mv "$DIR" "$ROOT/installer-old-$(date +%Y%m%d%H%M%S)" || { echo '  Could not set the previous installer copy aside.'; return 1; }
  fi
  mv "$SRC" "$DIR" || { echo '  Could not move the installer into place.'; return 1; }
  rmdir "$TMP"      # the now-empty unpack folder
  bash "$DIR/install/install.sh" --install-dir "$ROOT" "$@"
}
main "$@"
