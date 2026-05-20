# claude-statusline-tg

**Это надстройка (overlay), а не самостоятельный statusline.**

Берёт оригинальный
[RaiconY/claude-code-statusline](https://github.com/RaiconY/claude-code-statusline)
(автор — Илья Плужников, MIT) — он рендерит статусную строку Claude Code —
и докручивает поверх него Telegram-уведомления, когда подходишь к лимитам.

Никакого upstream-кода в этом репозитории нет. Install-скрипт честно тянет
свежий `statusline.js` напрямую из репозитория автора, а сверху ставит наш
`statusline-wrapper.py`. Все обновления самого statusline — у автора.

## Что добавляет overlay

Edge-fire Telegram-уведомления один раз при пересечении порога:

| Триггер | По умолчанию | Сообщение |
|---|---|---|
| 5-часовой rate-limit | > 80% | ⚠️ 5h rate-limit: NN% |
| 7-дневный rate-limit | > 80% | 🔴 7d rate-limit: NN% |
| Окно контекста | > 90% | 💀 context window: NN% — auto-compact soon |
| Drift CLAUDE.md / AGENTS.md / GEMINI.md | расхождение | 📝 md drift in &lt;dir&gt; |

Edge-fire = пришёл сигнал один раз, дальше молчит пока значение не уйдёт ниже
порога и не вернётся. State — `~/.claude/state/statusline-alerts.json`.

## Зависимости

- Node.js 18+ — нужен для upstream statusline.js
- Python 3.8+ — только стандартная библиотека (через pip ничего ставить не
  надо)
- Telegram-бот: токен от [@BotFather](https://t.me/BotFather), свой chat_id
  возьми у [@userinfobot](https://t.me/userinfobot)

## Установка

### macOS / Linux

```bash
git clone <repo-url> claude-statusline-tg
cd claude-statusline-tg
./install.sh
```

### Windows (PowerShell)

```powershell
git clone <repo-url> claude-statusline-tg
cd claude-statusline-tg
.\install.ps1
```

Если PowerShell ругается на signing — `Set-ExecutionPolicy -Scope Process Bypass -Force`
и запусти заново.

### После установки

1. Открой `~/.config/claude-statusline-tg.env` (на Windows —
   `%USERPROFILE%\.config\claude-statusline-tg.env`)
2. Впиши `TELEGRAM_BOT_TOKEN` (от @BotFather) и `TELEGRAM_CHAT_ID`
   (от @userinfobot)
3. Перезапусти Claude Code

Если оставить токен пустым — overlay всё равно нарисует statusline, просто без
пушей. Так можно поставить только сам statusline.

## Что куда кладётся

| Файл | Куда | Источник |
|---|---|---|
| `statusline.js` | `~/.claude/hooks/` | upstream RaiconY/claude-code-statusline (качается install-скриптом) |
| `statusline-wrapper.py` | `~/.claude/hooks/` | этот репозиторий (overlay) |
| `claude-statusline-tg.env` | `~/.config/` | шаблон из `.env.example` |
| блок `statusLine` в `settings.json` | `~/.claude/settings.json` | патчится install-скриптом, бэкап с timestamp |
| `statusline-alerts.json` | `~/.claude/state/` | создаётся overlay'ем |

## Конфиг

Wrapper читает конфиг из первого найденного источника:

1. env var `$CLAUDE_STATUSLINE_TG_CONFIG`
2. `~/.config/claude-statusline-tg.env` (default install location)
3. `<wrapper-dir>/.env`

Поля (см. `.env.example`):

```ini
TELEGRAM_BOT_TOKEN=123456:ABCDEF
TELEGRAM_CHAT_ID=123456789
THRESHOLD_5H=80
THRESHOLD_7D=80
THRESHOLD_CTX=90
STATE_FILE=~/.claude/state/statusline-alerts.json
```

## Обновление

- **Сам statusline (визуал, баги, новые сегменты)** — у автора:
  `https://github.com/RaiconY/claude-code-statusline`. Перезапусти install
  скрипт, он подтянет свежую версию из upstream.
- **Overlay (триггеры, формат TG-сообщений)** — `git pull` в этом репо и
  скопировать `statusline-wrapper.py` в `~/.claude/hooks/`. Или просто
  перезапустить install скрипт.

## Удаление

1. Из `~/.claude/settings.json` удалить блок `"statusLine"` (или восстановить
   `.bak`-файл, который install создал с timestamp).
2. `rm ~/.claude/hooks/statusline.js ~/.claude/hooks/statusline-wrapper.py`
3. `rm ~/.config/claude-statusline-tg.env ~/.claude/state/statusline-alerts.json`

## Лицензия

Overlay-код этого репозитория — MIT (см. `LICENSE`).
Upstream `statusline.js` принадлежит Илье Плужникову и распространяется по
своей MIT-лицензии — мы его не копируем, только подтягиваем при установке.
