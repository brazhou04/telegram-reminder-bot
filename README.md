# Telegram Reminder Bot

A small personal Telegram assistant backend for reminders, profile memory, and conversation history. It runs in polling mode for local development and is structured so webhook mode can be added later.

## Create a Telegram bot

1. Open Telegram and message `@BotFather`.
2. Run `/newbot`.
3. Follow the prompts and copy the bot token.
4. Put the token in `.env` as `TELEGRAM_BOT_TOKEN`.

## Setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env`:

```env
TELEGRAM_BOT_TOKEN=your-token-from-botfather
DATABASE_URL=sqlite:///data/bot.db
DEFAULT_TIMEZONE=America/Los_Angeles
```

## Run locally

```powershell
python -m app.main
```

The bot starts in polling mode. SQLite data is stored at `data/bot.db` by default, and editable Markdown memory is stored at `data/profile_memory.md`.

## Commands

```text
/start
/help
/remind in 30 minutes move laundry
/remind tomorrow 9am email Drew
/remind next Friday at 2pm apply to role
/list
/cancel 1
/remember Drew prefers morning emails
/memory
/forget Drew
```

## Notes

- Reminder times are parsed with `dateparser` using the user's stored timezone.
- Reminders are stored in UTC internally and displayed in local time.
- The reminder scheduler checks for due reminders once per minute.
- `/forget` only shows matching Markdown memory bullets for now. It does not delete automatically because a confirmation flow is not implemented yet.
- Do not commit `.env` or any real Telegram tokens.

## Tests

```powershell
pytest
```
