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
  <img src="docs/screenshots/02-post-preview.jpg" width="32%" alt="Post preview">
  <img src="docs/screenshots/03-channel-post.jpg" width="32%" alt="Post in the channel">
</p>
<p align="center"><sub>Main menu · post preview · the post in the channel</sub></p>

<p align="center">
  <img src="docs/screenshots/04-my-posts.jpg" width="32%" alt="My posts">
  <img src="docs/screenshots/05-filter-tags.jpg" width="32%" alt="Choosing tags for a selection">
  <img src="docs/screenshots/07-group-selection.jpg" width="32%" alt="Selection delivered to a group">
</p>
<p align="center"><sub>My posts · choosing tags for a selection · the selection in the client's group</sub></p>

## How it works

```mermaid
flowchart LR
    S[Seller] -- "category, photos, text,<br>price, tags, time" --> B((Bot))
    B -- "at the chosen time" --> C[(Channel feed)]
    O[Owner] -- "categories" --> B
    K[Client] -- "category, tags,<br>price range" --> B
    B -- "up to 20 matching posts" --> G[Client's group]
```

### Publishing a post

1. **Category** — chosen from the ones the owner created.
2. **Photos and videos** — up to 10, an album is fine; a post can also have none.
3. **Text** of the post.
4. **Price** in rubles — used by the price filter.
5. **Tags** — at least 1 and at most 10. Pick existing tags of the category or add your own (up to 5 new ones). Tags become hashtags in the post.
6. **Publication time** — right away, in an hour, tomorrow at 10:00 or any date and time within 7 days.

The bot shows a preview, and after confirmation publishes the post in the channel at the chosen time and notifies the author. A published post takes part in filtering for 7 days, then the author is told it has expired.

**Anti-spam:** a user can have only one post waiting for publication. To create another one, wait until it is published or delete it in **🗂 Мои посты**. An active post can be taken out of filtering there as well (it is also deleted from the channel if it is younger than 48 hours — Telegram does not let bots delete older messages).

### Filtered selection to your group

1. Create a group and add the bot to it — the group is linked to whoever added the bot (one group per user; adding the bot to another group moves the link there).
2. In the bot choose **🔎 Подборка в мою группу** → category → tags → price range (`100000-500000`, `до 1000000`, `от 50000` or any price).
3. The bot sends up to **20** newest active posts that have **all** the chosen tags. Posts already sent to this group are not sent again.

A selection can be requested once every **24 hours**. If nothing matches, the attempt is not counted. The owner has no limit, which is handy for testing.

### Owner

The owner (`OWNER` in `.env`) adds categories and turns them on and off. A disabled category can't be chosen for new posts or selections; already published posts stay in the channel.

All the limits above (7 days, 20 posts, 24 hours, 10/5 tags, 10 media) are settings in `.env`.

## Payments

Publishing is free for now. Paid posts (Robokassa, YooMoney or Telegram Payments) can be added in one place: `pay_for_ad` in [`app/services/payments.py`](app/services/payments.py), which is called before a post is created.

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
| `CHANNEL` | — | Channel for posts: `@username` or ID |
| `POSTGRES_URL` | — | `postgres://user:password@host:5432/db` |
| `REDIS_URL` | — | Redis for FSM state and post drafts |
| `REDIS_URL_SCHEDULER` | — | Redis database for scheduled jobs |
| `TIMEZONE` | `Europe/Moscow` | Time zone for dates users type and see |
| `AD_ACTIVE_DAYS` | `7` | How long a published post takes part in filtering |
| `MAX_PUBLISH_DELAY_DAYS` | `7` | How far ahead a post can be scheduled |
| `FILTER_LIMIT` | `20` | Posts per selection |
| `FILTER_COOLDOWN_HOURS` | `24` | Pause between selections of one user |
| `MAX_TAGS` / `MAX_NEW_TAGS` | `10` / `5` | Tags per post / new tags per post |
| `MAX_MEDIA` | `10` | Photos and videos per post (Telegram allows at most 10) |

Scheduled publications are stored in Redis and survive restarts; if the bot was down at publication time, the post is published as soon as it is back.

## Project structure

```text
bot.py                 # entry point
app/
├── config.py          # .env settings and limits
├── db/                # asyncpg pool, tables, queries (posts, tags, categories, groups)
├── filters/           # owner filter, command filter
├── handlers/          # menu, post creation, my posts, groups, selections, owner categories
├── keyboards/         # inline keyboards and callback data
├── logging_setup/     # rotating logs
├── middlewares/       # update logging
├── redis/             # FSM storage, media of post drafts
├── scheduler/         # publication, expiry and selection cooldown jobs
├── services/          # building and sending posts, payment hook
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
