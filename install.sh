#!/usr/bin/env bash
# Installs Claude Code statusline + Telegram-alert wrapper (mac / linux).
# Idempotent. Backs up settings.json before editing.

set -euo pipefail

REPO_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
CLAUDE_DIR="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
HOOKS_DIR="$CLAUDE_DIR/hooks"
SETTINGS="$CLAUDE_DIR/settings.json"
CONFIG_DST="$HOME/.config/claude-statusline-tg.env"

echo "▸ installing into: $HOOKS_DIR"
mkdir -p "$HOOKS_DIR" "$(dirname "$CONFIG_DST")"

# 1. Fetch upstream statusline.js (RaiconY/claude-code-statusline, MIT) from source.
#    We never bundle it — always pulled live at install time.
echo "▸ fetching upstream statusline.js from RaiconY/claude-code-statusline"
curl -fsSL https://raw.githubusercontent.com/RaiconY/claude-code-statusline/main/statusline.js \
  -o "$HOOKS_DIR/statusline.js"

# 2. Copy overlay wrapper into hooks dir.
cp "$REPO_DIR/statusline-wrapper.py" "$HOOKS_DIR/statusline-wrapper.py"
chmod +x "$HOOKS_DIR/statusline.js" "$HOOKS_DIR/statusline-wrapper.py"

# 3. Create config file from template if user hasn't already.
if [[ ! -f "$CONFIG_DST" ]]; then
  cp "$REPO_DIR/.env.example" "$CONFIG_DST"
  chmod 600 "$CONFIG_DST"
  echo "▸ created config template at $CONFIG_DST"
  echo "  EDIT IT and put your TELEGRAM_BOT_TOKEN + TELEGRAM_CHAT_ID."
else
  echo "▸ config already exists at $CONFIG_DST — leaving as-is"
fi

# 4. Patch settings.json.
if [[ ! -f "$SETTINGS" ]]; then
  echo '{}' > "$SETTINGS"
fi
cp "$SETTINGS" "${SETTINGS}.bak-$(date +%Y%m%d-%H%M%S)"

python3 - "$SETTINGS" "$HOOKS_DIR/statusline-wrapper.py" <<'PY'
import json, sys
path, cmd = sys.argv[1], sys.argv[2]
with open(path) as f:
    d = json.load(f)
d["statusLine"] = {"type": "command", "command": cmd, "padding": 0}
with open(path, "w") as f:
    json.dump(d, f, indent=2, ensure_ascii=False)
print(f"▸ patched {path} -> statusLine.command = {cmd}")
PY

echo
echo "✅ done. Restart Claude Code to see the new status line."
echo "   First Telegram alert will fire when a threshold is crossed."
