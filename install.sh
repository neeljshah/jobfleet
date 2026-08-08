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

read -r -p "Your first name (used to name your profile file): " NAME
NAME=${NAME:-me}
SLUG=$(echo "$NAME" | tr '[:upper:]' '[:lower:]' | tr -cd 'a-z0-9')
DEST="profiles/$SLUG.yaml"
if [ ! -f "$DEST" ]; then
  cp profiles/example.yaml "$DEST"
  echo "  created $DEST"
fi

RC="$HOME/.bashrc"; [ -n "${ZSH_VERSION:-}" ] && RC="$HOME/.zshrc"
grep -q JOBFLEET_PROFILE "$RC" 2>/dev/null || echo "export JOBFLEET_PROFILE=$SLUG" >> "$RC"

if [ -z "${ANTHROPIC_API_KEY:-}" ]; then
  read -r -p "Anthropic API key (console.anthropic.com, blank to skip): " KEY
  [ -n "$KEY" ] && echo "export ANTHROPIC_API_KEY=$KEY" >> "$RC"
fi

cat <<EOF

Done. Next:
  1. Edit $DEST  (resume path, what you want, your canned answers)
  2. ./.venv/bin/jobfleet doctor
  3. ./.venv/bin/jobfleet login     # sign in once, sessions persist
  4. ./.venv/bin/jobfleet dash      # control panel + stop button
  5. ./.venv/bin/jobfleet run

Stop everything at any time:  ./.venv/bin/jobfleet stop
EOF
