# Bot_Admin_Aiogram3

A Telegram group administrator bot built with Python and the aiogram 3 framework. It provides moderation features for Telegram groups.

## Features

- Ban / Unban users with duration support (minutes, hours, days)
- Mute / Unmute users with duration support
- Ban list and mute list tracking
- SQLite database for persistent moderation data
- User ID lookup
- Random number generation (`/roll`)
- Welcome messages for new members
- Help menu with inline keyboard

## Tech Stack

- **Language:** Python 3.12
- **Framework:** aiogram 3.x (async Telegram Bot API)
- **Database:** SQLite via aiosqlite
- **Runtime:** asyncio

## Project Structure

- `main.py` — Bot initialization and polling startup
- `start.py` — Entry point (runs asyncio event loop)
- `config.py` — Reads `BOT_TOKEN` from environment variable
- `handlers.py` — All command and message handlers
- `database/` — DB initialization and schema (`bans`, `mutes` tables)
- `functions/` — Utility functions (admin checks, time parsing)
- `keyboards/` — Inline keyboard definitions
- `messages/` — Bot response strings and error messages

## Configuration

- `BOT_TOKEN` — Set as a Replit Secret. Obtain from @BotFather on Telegram.

## Running

The workflow runs `python start.py` which starts the bot in polling mode.
