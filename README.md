# ad-finder

[![CI](https://github.com/XEQU4/ad-finder/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/XEQU4/ad-finder/actions/workflows/ci.yml)
![Python 3.13](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![aiogram 3](https://img.shields.io/badge/aiogram-3-2CA5E0?logo=telegram&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-asyncpg-4169E1?logo=postgresql&logoColor=white)
![Redis](https://img.shields.io/badge/Redis-FSM%20%2B%20jobs-DC382D?logo=redis&logoColor=white)
[![MIT License](https://img.shields.io/badge/License-MIT-green)](LICENSE)

**English** | [Русский](./README.ru.md)

A Telegram bot for a classified ads channel. Users publish posts to a shared channel through the bot, and anyone can get a **filtered selection** of posts (by category, tags and price) delivered to their own group instead of scrolling through the whole feed.

Built as a commissioned project on aiogram 3 with PostgreSQL, Redis and APScheduler.

## Screenshots

<p align="center">
  <img src="docs/screenshots/01-menu.jpg" width="32%" alt="Main menu">
  <img src="docs/screenshots/06-tags.jpg" width="32%" alt="Choosing tags">
  <img src="docs/screenshots/02-post-preview.jpg" width="32%" alt="Post preview">
</p>
<p align="center"><sub>Main menu · tags for a new post · preview</sub></p>

<p align="center">
  <img src="docs/screenshots/07-time.jpg" width="32%" alt="Publication time">
  <img src="docs/screenshots/04-waiting.jpg" width="32%" alt="Waiting posts">
  <img src="docs/screenshots/03-channel-post.jpg" width="32%" alt="Post in the channel">
</p>
<p align="center"><sub>Publication time · waiting posts · the post in the channel</sub></p>

<p align="center">
  <img src="docs/screenshots/05-groups.jpg" width="32%" alt="My groups">
  <img src="docs/screenshots/08-selection.jpg" width="32%" alt="Choosing groups for a selection">
  <img src="docs/screenshots/09-group-post.jpg" width="32%" alt="A post delivered to a group">
</p>
<p align="center"><sub>My groups · choosing groups for a selection · a post delivered to a group</sub></p>

## How it works

```mermaid
flowchart LR
    S[Seller] -- "category, photos, text,<br>price, tags, time" --> B((Bot))
    B -- "at the chosen time" --> C[(Channel feed)]
    O[Owner] -- "categories" --> B
    K[Client] -- "category, tags,<br>price range" --> B
    B -- "up to 20 matching posts,<br>then every new one" --> G[Client's group]
```

### Publishing a post

1. **Category**: one of those created by an admin.
2. **Photos or videos with the text as the caption**, in one message (up to 10, an album is fine), or just text.
3. **Price** in rubles, used by the price filter.
4. **Contact**: a phone number or @username, can be skipped.
5. **Tags**: 1 to 10. Pick the category's tags or type your own separated by spaces, like hashtags (up to 5 new ones).
6. **Publication time**: "🚀 Сразу" (now) or "🕓 Выбрать время": the time is changed with ±1 day, ±1 hour, ±10 minutes buttons or typed, within 7 days.
7. **Display period**: 3, 7, 14 or 30 days, or any number up to 30.

The bot shows a preview with "Верно" (correct) and "Отменить" (cancel), publishes the post at the chosen time and tells the author. A published post takes part in selections for the chosen period.

To prevent spam a user can have **1** post waiting for publication, the owner and admins have no limit ("publish now" is not limited). **🕓 Ожидают** lists them 5 per page, each with its time (press to change it), "Опубликовать сейчас" (publish now) and "Удалить" (delete). In **📢 Опубликованные** a post can be taken out of selections; it is also deleted from the channel if it is less than 48 hours old (Telegram does not let bots delete older messages).

### My groups

Every user has their own groups, any number of them. **The bot must be an admin of the group.** If the bot is already there, write `/addgroup` in the group and press the button under the bot's answer (works for anonymous admins too). **➕ Добавить группу** opens Telegram's screen for adding the bot; the group is linked to whoever added the bot if they are its admin (`/addgroup` does the same). If the bot is already in the group, **🔄 Обновить** finds it, checks the bot's rights and drops groups the bot was removed from. When the bot is removed from a group, the group leaves the list and its owner is told.

Groups are listed 10 per page, each with a 🟢/🔴 switch (a disabled group gets no selections) and a filter button. **⚙️ Общий фильтр** (the common filter) works in every group without its own; a group's own filter replaces it only there.

**🔔 Автоподборка** (automatic selection, on the same screen) sends every new matching post to the enabled groups right after publication.

### Selection

1. **🔎 Подборка** → pick groups (10 per page, enabled ones are picked already) → "Продолжить".
2. **By the groups' filters** (each group's own or the common one) or **a filter set now**: category, tags, price range (`100000-500000`, `до 1000000`, `от 50000` or any price).
3. Each group gets up to **20** of the newest posts that have **all** chosen tags. A post never comes to the same group twice. When everything is sent, the bot reports per group.

One selection per **10 minutes**. If nothing was sent, the attempt does not count. The owner has no pause.

### Owner and admins

The owner (`OWNER` in `.env`) adds admins in **👥 Админы** by ID or a forwarded message, and removes them. Admins differ from regular users only in posting for free and having no limit on waiting posts; they also manage categories and get logs. Only the owner sees the "👥 Админы" button. Admins can also be set in `.env` (`ADMINS`).

In **📣 Канал** the owner changes the channel for posts: add the bot to the new channel as an admin with the right to post, then send its @username, a link or a forwarded post. The bot checks its rights first. Waiting posts go to the new channel, published ones stay in the old one. The choice is saved in the database and wins over `CHANNEL` in `.env`.

**Handing the bot over:** **👥 Админы → 🔑 Передать бота**, the new owner's ID and a confirmation. The new owner gets a clean bot: posts, categories, users, groups and admins are wiped, the bot leaves the old channel and groups, and `/logs` shows nothing from before. Stars for paid posts that were not published yet are returned. `OWNER`, `ADMINS` and `CHANNEL` in `.env` are ignored from then on, until `OWNER` is changed there. The bot's account is transferred separately in @BotFather.

All limits above (days, 20 posts, 10 minutes, 10/5 tags, 10 media) can be changed in `.env`.

### Logs

`/logs` in a private chat with the bot sends a zip archive with the logs of the last day, `/logs 3` of the last three (up to 14). It works for the owner and admins. Tokens and passwords are cut out, but logs contain users' IDs and messages, so keep the archive private.

## Payments

Publishing is free by default. Set `POST_PRICE_STARS` in `.env` to charge [Telegram Stars](https://core.telegram.org/bots/payments-stars) for each day of display: at `5`, a 7-day post costs 35 ⭐. No payment provider is needed, and the owner always posts for free.

The post is created only after the payment. If it can't be created, or the author deletes it before publication, the Stars are returned automatically; a payment interrupted by a restart is finished on the next start. The code is in [`app/services/payments.py`](app/services/payments.py).

## Quick start (Docker)

1. Create a bot with [@BotFather](https://t.me/BotFather) and copy its token.
2. Create a channel and add the bot as an admin with the right to **post messages** (and **delete messages**, so users can remove their fresh posts).
3. Clone the project and create `.env`:

   ```sh
   git clone https://github.com/XEQU4/ad-finder.git
   cd ad-finder
   cp .env.example .env
   ```

   Set `BOT_TOKEN`, your Telegram ID in `OWNER` and the channel in `CHANNEL` (`@username` or `-100…` ID). Database and Redis addresses are set by Compose.
4. Start it:

   ```sh
   docker compose up -d --build
   docker compose logs -f bot
   ```

5. Open the bot, send `/start` and add the first categories in **🗃 Управление категориями**.

## Run without Docker

Requires Python 3.13, [uv](https://docs.astral.sh/uv/), PostgreSQL and Redis.

```sh
uv sync
cp .env.example .env   # fill in BOT_TOKEN, OWNER, CHANNEL and the database/Redis URLs
uv run python bot.py
```

Tables are created automatically on the first start.

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `BOT_TOKEN` | — | Token from @BotFather |
| `OWNER` | — | Telegram ID of the owner |
| `CHANNEL` | — | Channel for posts: `@username` or ID; the owner can change it in the bot |
| `POSTGRES_URL` | — | `postgres://user:password@host:5432/db` |
| `REDIS_URL` | — | Redis for FSM state and post drafts |
| `REDIS_URL_SCHEDULER` | — | Redis database for scheduled jobs |
| `SUPPORT` | — | Telegram ID of the tech support: an admin from the first start, also after the bot is handed over. The owner sees it among the admins and can remove it |
| `ADMINS` | — | Telegram IDs of admins, separated by commas (not needed for the owner); others are added in the bot |
| `TIMEZONE` | `Europe/Moscow` | Time zone for dates users type and see |
| `MAX_ACTIVE_DAYS` | `30` | The longest display period an author can choose |
| `AD_ACTIVE_DAYS` | `7` | Display period of posts created before authors could choose it |
| `POST_PRICE_STARS` | `0` | Price of one day of display in Telegram Stars; `0` means free |
| `MAX_PUBLISH_DELAY_DAYS` | `7` | How far ahead a post can be scheduled |
| `FILTER_LIMIT` | `20` | Posts per selection |
| `FILTER_COOLDOWN_MINUTES` | `10` | Pause between selections of one user, in minutes (0: no pause) |
| `MAX_WAITING_POSTS` | `1` | Posts of a user waiting for publication (no limit for the owner and admins) |
| `MAX_GROUPS` | `0` | Groups per user (0: no limit) |
| `MAX_TAGS` / `MAX_NEW_TAGS` | `10` / `5` | Tags per post / new tags per post |
| `MAX_MEDIA` | `10` | Photos and videos per post (Telegram allows at most 10) |

Scheduled publications are stored in Redis and survive restarts; if the bot was down at publication time, the post is published as soon as it is back.

## Project structure

```text
bot.py                 # entry point
app/
├── config.py          # .env settings and limits
├── db/                # asyncpg pool, tables, queries (posts, tags, categories, groups, filters, payments)
├── filters/           # owner filter, command filter
├── handlers/          # menu, post creation, my posts, groups, selections, payments, owner categories
├── keyboards/         # inline keyboards and callback data
├── logging_setup/     # rotating logs
├── middlewares/       # update logging
├── redis/             # FSM storage, media of post drafts
├── scheduler/         # publication, expiry and selection cooldown jobs
├── services/          # sending posts, automatic delivery, payments
└── utils/             # parsing prices, tags and dates; FSM states
tests/                 # unit, SQL and end-to-end tests
```

## Development

```sh
uv sync
uv run pytest
uv run ruff check .
```

Unit tests need nothing. SQL and end-to-end tests need an empty PostgreSQL database and are skipped without it:

```sh
TEST_POSTGRES_URL=postgres://postgres:postgres@localhost:5432/adfinder_test uv run pytest
```

The end-to-end test drives the whole bot through the aiogram dispatcher with a fake Telegram: the owner adds a category, a seller publishes a post with an album, a client links a group and receives a selection.

## License

[MIT](LICENSE) · [XEQU4](https://github.com/XEQU4)
