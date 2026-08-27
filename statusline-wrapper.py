#!/usr/bin/env python3
"""
Claude Code statusline wrapper with Telegram limit alerts — v2 (gateway outbox).

Based on atomachinskiy/claude-statusline-tg (MIT, by Andrey) + RaiconY/
claude-code-statusline statusline.js (MIT, Ilya Pluzhnikov), adapted for the
claude5 server so alerts go through the tg-gateway instead of a direct
sendMessage:

  1) Reads the JSON Claude Code feeds to the statusLine command on stdin.
  2) Pipes it to statusline.js (next to this file) to render the bar.
  3) On a threshold edge (false->true), pushes a one-shot Telegram alert.

Delivery, in order of preference:
  - GATEWAY OUTBOX (v2): drop a `reply` request into the tg-gateway outbox and
    let the daemon send it (it owns the token + formatting; no extra bot, no
    409). Used when TELEGRAM_OUTBOX_DIR (or $TELEGRAM_STATE_DIR/outbox) exists.
  - DIRECT sendMessage (v1 fallback): only if no outbox and a token is set.

Config (env or a file at $CLAUDE_STATUSLINE_TG_CONFIG /
~/.config/claude-statusline-tg.env / <dir>/.env):
  TELEGRAM_CHAT_ID=133005510          (required; оператор, все алерты; можно список через запятую)
  TELEGRAM_CLIENT_CHAT_ID=403122216   (клиент: только лимиты, человеческим языком)
  TELEGRAM_OUTBOX_DIR=/.../outbox     (v2; auto from $TELEGRAM_STATE_DIR/outbox)
  TELEGRAM_BOT_TOKEN=123:ABC          (only for the direct fallback)
  THRESHOLD_5H=80  THRESHOLD_7D=80  THRESHOLD_CTX=90
  STATE_FILE=~/.claude/state/statusline-alerts.json
"""

import sys
import os
from datetime import datetime
import json
import uuid
import subprocess
import urllib.request
import urllib.parse

WRAPPER_DIR = os.path.dirname(os.path.abspath(__file__))
STATUSLINE_JS = os.path.join(WRAPPER_DIR, "statusline.js")

DEFAULT_STATE_FILE = os.path.expanduser("~/.claude/state/statusline-alerts.json")
DEFAULT_THRESHOLDS = {"5H": 80.0, "7D": 80.0, "CTX": 90.0}


def load_config():
    cfg = {}
    for path in (
        os.environ.get("CLAUDE_STATUSLINE_TG_CONFIG"),
        os.path.expanduser("~/.config/claude-statusline-tg.env"),
        os.path.join(WRAPPER_DIR, ".env"),
    ):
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
        "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "TELEGRAM_CLIENT_CHAT_ID",
        "TELEGRAM_OUTBOX_DIR",
        "TELEGRAM_STATE_DIR", "THRESHOLD_5H", "THRESHOLD_7D", "THRESHOLD_CTX",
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


def resolve_outbox(cfg):
    d = cfg.get("TELEGRAM_OUTBOX_DIR")
    if not d:
        state = cfg.get("TELEGRAM_STATE_DIR") or os.environ.get("TELEGRAM_STATE_DIR")
        if state:
            d = os.path.join(state, "outbox")
    if d:
        d = os.path.expanduser(d)
        if os.path.isdir(d):
            return d
    return None


def send_alert(cfg, text, chat_id=None):
    chat_id = chat_id or cfg.get("TELEGRAM_CHAT_ID")
    if not chat_id:
        return
    # список получателей через запятую — по одному запросу на каждого
    ids = [c.strip() for c in str(chat_id).split(",") if c.strip()]
    if len(ids) > 1:
        for one in ids:
            send_alert(cfg, text, one)
        return
    chat_id = ids[0] if ids else chat_id
    # v2: hand the message to tg-gateway via its outbox (it owns the token).
    outbox = resolve_outbox(cfg)
    if outbox:
        try:
            rid = uuid.uuid4().hex
            payload = {"id": rid, "tool": "reply", "args": {"chat_id": str(chat_id), "text": text}}
            tmp = os.path.join(outbox, f".req-{rid}.tmp")
            final = os.path.join(outbox, f"req-{rid}.json")
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False)
            os.replace(tmp, final)
            return
        except Exception:
            pass  # fall through to direct send
    # v1 fallback: direct sendMessage (needs a token).
    token = cfg.get("TELEGRAM_BOT_TOKEN")
    if not token:
        return
    body = urllib.parse.urlencode({
        "chat_id": chat_id, "text": text, "disable_web_page_preview": "true",
    }).encode()
    try:
        urllib.request.urlopen(
            f"https://api.telegram.org/bot{token}/sendMessage", data=body, timeout=5,
        )
    except Exception:
        pass


def human_reset(bucket):
    """«сброс в 14:20» из resets_at, в местном времени машины."""
    ts = bucket.get("resets_at")
    if not ts:
        return ""
    try:
        s = str(ts).replace("Z", "+00:00")
        when = datetime.fromisoformat(s).astimezone()
        now = datetime.now().astimezone()
        if (when - now).total_seconds() > 20 * 3600:
            return f", сброс {when.strftime('%d.%m в %H:%M')}"
        return f", сброс в {when.strftime('%H:%M')}"
    except Exception:
        return ""


def compute_triggers(data, thresholds):
    triggers, labels, client = {}, {}, {}

    rl = data.get("rate_limits") or {}
    fh = rl.get("five_hour") or {}
    sd = rl.get("seven_day") or {}

    if fh.get("used_percentage") not in (None, ""):
        pct = float(fh["used_percentage"])
        triggers["rl_5h"] = pct > thresholds["5H"]
        labels["rl_5h"] = f"⚠️ 5h rate-limit: {int(round(pct))}% (>{int(thresholds['5H'])}%)"
        client["rl_5h"] = (
            f"⚠️ Израсходовано {int(round(pct))}% пятичасового лимита{human_reset(fh)}. "
            "Скоро перестану отвечать до сброса — большие задачи лучше начать после него."
        )

    if sd.get("used_percentage") not in (None, ""):
        pct = float(sd["used_percentage"])
        triggers["rl_7d"] = pct > thresholds["7D"]
        labels["rl_7d"] = f"🔴 7d rate-limit: {int(round(pct))}% (>{int(thresholds['7D'])}%)"
        client["rl_7d"] = (
            f"🔴 Израсходовано {int(round(pct))}% недельного лимита{human_reset(sd)}. "
            "Дальше стоит беречь запрос: тяжёлые задачи с картинками съедают его быстрее всего."
        )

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
    paths = [os.path.join(work_dir, f) for f in ("CLAUDE.md", "AGENTS.md", "GEMINI.md")]
    if all(os.path.exists(p) for p in paths):
        try:
            contents = []
            for p in paths:
                with open(p, encoding="utf-8") as f:
                    contents.append(f.read().replace("\r\n", "\n"))
            triggers["md_drift"] = not (contents[0] == contents[1] == contents[2])
            labels["md_drift"] = (
                f"📝 md drift in {os.path.basename(work_dir)} — "
                f"CLAUDE.md / AGENTS.md / GEMINI.md diverged"
            )
        except Exception:
            pass

    return triggers, labels, client, work_dir


def main():
    raw = sys.stdin.read()
    render_statusline(raw)

    try:
        cfg = load_config()
        if not cfg.get("TELEGRAM_CHAT_ID"):
            return

        thresholds = {
            "5H": float(cfg.get("THRESHOLD_5H", DEFAULT_THRESHOLDS["5H"])),
            "7D": float(cfg.get("THRESHOLD_7D", DEFAULT_THRESHOLDS["7D"])),
            "CTX": float(cfg.get("THRESHOLD_CTX", DEFAULT_THRESHOLDS["CTX"])),
        }
        state_file = os.path.expanduser(cfg.get("STATE_FILE", DEFAULT_STATE_FILE))

        data = json.loads(raw)
        triggers, labels, client_labels, work_dir = compute_triggers(data, thresholds)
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
            send_alert(cfg, "\n".join(lines))

            # Клиенту — только про лимиты и человеческим языком: технические
            # «ctx 90%» и «md drift» ему не нужны, а про исчерпанный лимит он
            # иначе узнаёт только по тишине бота (Кэт, 26.08.2026).
            client_chat = cfg.get("TELEGRAM_CLIENT_CHAT_ID")
            if client_chat:
                mine = [client_labels[k] for k in fired if k in client_labels]
                if mine:
                    send_alert(cfg, "\n\n".join(mine), client_chat)
    except Exception:
        pass


if __name__ == "__main__":
    main()
