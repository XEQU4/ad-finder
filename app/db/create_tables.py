import logging

from asyncpg import exceptions

from app.db.pool import db

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    telegram_id         BIGINT PRIMARY KEY,
    username            TEXT,
    first_name          TEXT,
    role                TEXT NOT NULL DEFAULT 'user',
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS categories (
    id                  SERIAL PRIMARY KEY,
    name                TEXT NOT NULL UNIQUE,
    is_active           BOOLEAN NOT NULL DEFAULT TRUE,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS tags (
    id                  SERIAL PRIMARY KEY,
    category_id         INT NOT NULL REFERENCES categories(id) ON DELETE CASCADE,
    name                TEXT NOT NULL,
    created_by          BIGINT,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (category_id, name)
);

DO $$ BEGIN
    CREATE TYPE ad_status AS ENUM ('scheduled', 'active', 'expired');
EXCEPTION
    WHEN duplicate_object THEN NULL;
END $$;

CREATE TABLE IF NOT EXISTS advertisements (
    id                  SERIAL PRIMARY KEY,
    owner_telegram_id   BIGINT NOT NULL REFERENCES users(telegram_id) ON DELETE CASCADE,
    category_id         INT NOT NULL REFERENCES categories(id),
    description         TEXT NOT NULL,
    price               BIGINT NOT NULL CHECK (price > 0),
    status              ad_status NOT NULL DEFAULT 'scheduled',
    publish_at          TIMESTAMPTZ NOT NULL,
    expires_at          TIMESTAMPTZ,
    channel_message_id  BIGINT,
    channel_message_ids BIGINT[],
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS ad_tags (
    ad_id               INT NOT NULL REFERENCES advertisements(id) ON DELETE CASCADE,
    tag_id              INT NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (ad_id, tag_id)
);

CREATE TABLE IF NOT EXISTS ad_media (
    ad_id               INT NOT NULL REFERENCES advertisements(id) ON DELETE CASCADE,
    position            INT NOT NULL,
    file_id             TEXT NOT NULL,
    media_type          TEXT NOT NULL CHECK (media_type IN ('photo', 'video')),
    PRIMARY KEY (ad_id, position)
);

-- One group per user: posts picked by the filter are sent there
CREATE TABLE IF NOT EXISTS telegram_groups (
    group_id            BIGINT PRIMARY KEY,
    title               TEXT,
    owner_telegram_id   BIGINT NOT NULL UNIQUE REFERENCES users(telegram_id) ON DELETE CASCADE,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Posts already sent to a group are not sent there again
CREATE TABLE IF NOT EXISTS group_sent_ads (
    group_id            BIGINT NOT NULL REFERENCES telegram_groups(group_id) ON DELETE CASCADE ON UPDATE CASCADE,
    ad_id               INT NOT NULL REFERENCES advertisements(id) ON DELETE CASCADE,
    sent_at             TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (group_id, ad_id)
);

-- A user can have only one post waiting for publication (anti-spam rule from the brief)
CREATE UNIQUE INDEX IF NOT EXISTS uq_ads_one_scheduled_per_user
    ON advertisements (owner_telegram_id) WHERE status = 'scheduled';

CREATE INDEX IF NOT EXISTS idx_ads_active_category_price
    ON advertisements (category_id, price) WHERE status = 'active';
CREATE INDEX IF NOT EXISTS idx_ads_owner ON advertisements (owner_telegram_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_ad_tags_tag ON ad_tags (tag_id);

-- Added later: every message of a published album
ALTER TABLE advertisements ADD COLUMN IF NOT EXISTS channel_message_ids BIGINT[];
"""


async def create_tables() -> None:
    log.info("[DB] Initializing database tables...")
    pool = await db.get_pool()

    async with pool.acquire() as conn:
        try:
            async with conn.transaction():
                await conn.execute(SCHEMA)
        except exceptions.PostgresError as err:
            log.critical(f"[DB] Tables are not created, so the bot is stopped! Error - {err}")
            raise

    log.info("[DB] All tables are ready")
