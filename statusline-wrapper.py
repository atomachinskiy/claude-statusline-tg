#!/usr/bin/env python3
"""
Claude Code statusline wrapper with Telegram alerts.

What it does:
  1) Reads the JSON Claude Code feeds to the statusLine command on stdin.
  2) Pipes it to statusline.js (must live next to this file) so the regular
     status line renders normally in the terminal.
  3) Parses the same JSON, compares it to the previous tick's state, and
     pushes a one-shot Telegram alert when a threshold is crossed
     (false -> true edge).

Triggers (defaults):
  - 5h rate-limit  > 80%
  - 7d rate-limit  > 80%
  - context window > 90% of capacity
  - CLAUDE.md / AGENTS.md / GEMINI.md drift in the project dir

Config: set env vars, or drop a file at one of these paths:
  - $CLAUDE_STATUSLINE_TG_CONFIG
  - ~/.config/claude-statusline-tg.env
  - <wrapper-dir>/.env

  TELEGRAM_BOT_TOKEN=123456:ABCDEF
  TELEGRAM_CHAT_ID=133005510
  THRESHOLD_5H=80
  THRESHOLD_7D=80
  THRESHOLD_CTX=90
  STATE_FILE=~/.claude/state/statusline-alerts.json  (optional override)

If TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID is missing, the wrapper still
renders the status line but skips alerts silently.

License: MIT. Bundled statusline.js by Ilya Pluzhnikov
(https://github.com/RaiconY/claude-code-statusline) — MIT, kept verbatim.
"""

import sys
import os
import json
import subprocess
import urllib.request
import urllib.parse

WRAPPER_DIR = os.path.dirname(os.path.abspath(__file__))
STATUSLINE_JS = os.path.join(WRAPPER_DIR, "statusline.js")

DEFAULT_STATE_FILE = os.path.expanduser("~/.claude/state/statusline-alerts.json")
DEFAULT_THRESHOLDS = {"5H": 80.0, "7D": 80.0, "CTX": 90.0}


def load_config():
    cfg = {}
    candidates = [
        os.environ.get("CLAUDE_STATUSLINE_TG_CONFIG"),
        os.path.expanduser("~/.config/claude-statusline-tg.env"),
        os.path.join(WRAPPER_DIR, ".env"),
    ]
    for path in candidates:
        if not path or not os.path.exists(path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    k, _, v = line.partition("=")
                    cfg[k.strip()] = v.strip().strip('"').strip("'")
        except Exception:
            pass
    for k in (
        "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID",
        "THRESHOLD_5H", "THRESHOLD_7D", "THRESHOLD_CTX",
        "STATE_FILE",
    ):
        if os.environ.get(k):
            cfg[k] = os.environ[k]
    return cfg


def render_statusline(raw):
    try:
        proc = subprocess.run(
            ["node", STATUSLINE_JS],
            input=raw, capture_output=True, text=True, timeout=5,
        )
        sys.stdout.write(proc.stdout)
        sys.stdout.flush()
        try:
            sys.stdout.close()
        except Exception:
            pass
    except Exception:
        pass


def send_telegram(token, chat_id, text):
    body = urllib.parse.urlencode({
        "chat_id": chat_id,
        "text": text,
        "disable_web_page_preview": "true",
    }).encode()
    try:
        urllib.request.urlopen(
            f"https://api.telegram.org/bot{token}/sendMessage",
            data=body, timeout=5,
        )
    except Exception:
        pass


def compute_triggers(data, thresholds):
    triggers, labels = {}, {}

    rl = data.get("rate_limits") or {}
    fh = rl.get("five_hour") or {}
    sd = rl.get("seven_day") or {}

    if fh.get("used_percentage") not in (None, ""):
        pct = float(fh["used_percentage"])
        triggers["rl_5h"] = pct > thresholds["5H"]
        labels["rl_5h"] = f"⚠️ 5h rate-limit: {int(round(pct))}% (>{int(thresholds['5H'])}%)"

    if sd.get("used_percentage") not in (None, ""):
        pct = float(sd["used_percentage"])
        triggers["rl_7d"] = pct > thresholds["7D"]
        labels["rl_7d"] = f"🔴 7d rate-limit: {int(round(pct))}% (>{int(thresholds['7D'])}%)"

    cw = data.get("context_window") or {}
    total = cw.get("total_input_tokens")
    size = cw.get("context_window_size")
    if total and size:
        ratio_pct = (float(total) / float(size)) * 100.0
        triggers["ctx"] = ratio_pct > thresholds["CTX"]
        labels["ctx"] = (
            f"💀 context window: {int(round(ratio_pct))}% "
            f"(>{int(thresholds['CTX'])}%) — auto-compact soon"
        )

    work_dir = (data.get("workspace") or {}).get("current_dir") or os.getcwd()
    paths = [
        os.path.join(work_dir, f)
        for f in ("CLAUDE.md", "AGENTS.md", "GEMINI.md")
    ]
    if all(os.path.exists(p) for p in paths):
        try:
            contents = []
            for p in paths:
                with open(p, encoding="utf-8") as f:
                    contents.append(f.read().replace("\r\n", "\n"))
            drift = not (contents[0] == contents[1] == contents[2])
            triggers["md_drift"] = drift
            labels["md_drift"] = (
                f"📝 md drift in {os.path.basename(work_dir)} — "
                f"CLAUDE.md / AGENTS.md / GEMINI.md diverged"
            )
        except Exception:
            pass

    return triggers, labels, work_dir


def main():
    raw = sys.stdin.read()
    render_statusline(raw)

    try:
        cfg = load_config()
        token = cfg.get("TELEGRAM_BOT_TOKEN")
        chat_id = cfg.get("TELEGRAM_CHAT_ID")
        if not token or not chat_id:
            return

        thresholds = {
            "5H": float(cfg.get("THRESHOLD_5H", DEFAULT_THRESHOLDS["5H"])),
            "7D": float(cfg.get("THRESHOLD_7D", DEFAULT_THRESHOLDS["7D"])),
            "CTX": float(cfg.get("THRESHOLD_CTX", DEFAULT_THRESHOLDS["CTX"])),
        }

        state_file = os.path.expanduser(cfg.get("STATE_FILE", DEFAULT_STATE_FILE))

        data = json.loads(raw)
        triggers, labels, work_dir = compute_triggers(data, thresholds)
        if not triggers:
            return

        session_id = data.get("session_id") or "unknown"
        os.makedirs(os.path.dirname(state_file), exist_ok=True)
        state = {}
        if os.path.exists(state_file):
            try:
                with open(state_file, encoding="utf-8") as f:
                    state = json.load(f)
            except Exception:
                state = {}

        session_state = state.get(session_id, {})
        fired = []
        for key, hit in triggers.items():
            prev = bool(session_state.get(key, False))
            if hit and not prev:
                fired.append(key)
            session_state[key] = bool(hit)
        state[session_id] = session_state

        try:
            with open(state_file, "w", encoding="utf-8") as f:
                json.dump(state, f, indent=2)
        except Exception:
            pass

        if fired:
            lines = [labels[k] for k in fired if k in labels]
            lines.append("")
            lines.append(f"session: {session_id[:8]}…")
            lines.append(f"dir: {work_dir}")
            send_telegram(token, chat_id, "\n".join(lines))
    except Exception:
        pass


if __name__ == "__main__":
    main()
