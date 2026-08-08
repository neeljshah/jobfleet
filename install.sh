#!/usr/bin/env bash
# jobfleet installer (macOS / Linux). Run from the repo root:
#   bash install.sh
#
# Installs into a local venv. Touches nothing outside this folder and
# ~/.jobfleet. Nothing runs on its own after this -- you start it by hand.
set -euo pipefail
cd "$(dirname "$0")"

echo "jobfleet installer"

command -v python3 >/dev/null || { echo "Python 3.10+ required"; exit 1; }
echo "  python $(python3 -c 'import sys;print("%d.%d"%sys.version_info[:2])')"

[ -d .venv ] || python3 -m venv .venv
./.venv/bin/pip install --quiet --upgrade pip
echo "  installing dependencies..."
./.venv/bin/pip install --quiet -e ".[all]"
echo "  installing Chrome driver..."
./.venv/bin/python -m playwright install chrome

mkdir -p "$HOME/.jobfleet"

RC="$HOME/.bashrc"; [ -n "${ZSH_VERSION:-}" ] && RC="$HOME/.zshrc"
if [ -z "${ANTHROPIC_API_KEY:-}" ]; then
  echo
  echo "  You need an Anthropic API key: https://console.anthropic.com"
  read -r -p "  Paste it here (or leave blank to set it later): " KEY
  if [ -n "$KEY" ]; then
    grep -q ANTHROPIC_API_KEY "$RC" 2>/dev/null || echo "export ANTHROPIC_API_KEY=$KEY" >> "$RC"
    export ANTHROPIC_API_KEY="$KEY"
  fi
fi

# Build the profile from their resume rather than making them edit YAML.
echo
./.venv/bin/jobfleet setup || true

cat <<EOF

Installed. From here:
  ./.venv/bin/jobfleet doctor       what is wired up, and what is missing
  ./.venv/bin/jobfleet login        sign in once; sessions persist
  ./.venv/bin/jobfleet run --dry    a full cycle that submits nothing
  ./.venv/bin/jobfleet dash         watch it, and stop it

Stop everything at any time:  ./.venv/bin/jobfleet stop
Tip: add ./.venv/bin to your PATH and drop the long prefix.
EOF
