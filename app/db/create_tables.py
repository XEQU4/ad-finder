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

-- Groups of users: selections of posts are sent there
CREATE TABLE IF NOT EXISTS telegram_groups (
    group_id            BIGINT PRIMARY KEY,
    title               TEXT,
    owner_telegram_id   BIGINT NOT NULL REFERENCES users(telegram_id) ON DELETE CASCADE,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Posts already sent to a group are not sent there again
CREATE TABLE IF NOT EXISTS group_sent_ads (
    group_id            BIGINT NOT NULL REFERENCES telegram_groups(group_id) ON DELETE CASCADE ON UPDATE CASCADE,
    ad_id               INT NOT NULL REFERENCES advertisements(id) ON DELETE CASCADE,
    sent_at             TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (group_id, ad_id)
);

CREATE INDEX IF NOT EXISTS idx_ads_active_category_price
    ON advertisements (category_id, price) WHERE status = 'active';
CREATE INDEX IF NOT EXISTS idx_ads_owner ON advertisements (owner_telegram_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_ad_tags_tag ON ad_tags (tag_id);

-- Added later: every message of a published album
ALTER TABLE advertisements ADD COLUMN IF NOT EXISTS channel_message_ids BIGINT[];

-- Added later: how many days the author chose to show the post (NULL for old posts: AD_ACTIVE_DAYS is used)
ALTER TABLE advertisements ADD COLUMN IF NOT EXISTS active_days INT;
ALTER TABLE advertisements ADD COLUMN IF NOT EXISTS contact TEXT;

-- Added later: any number of posts can wait for publication, and a user can have many groups
DROP INDEX IF EXISTS uq_ads_one_scheduled_per_user;
ALTER TABLE telegram_groups DROP CONSTRAINT IF EXISTS telegram_groups_owner_telegram_id_key;
ALTER TABLE telegram_groups ADD COLUMN IF NOT EXISTS is_enabled BOOLEAN NOT NULL DEFAULT TRUE;
CREATE INDEX IF NOT EXISTS idx_groups_owner ON telegram_groups (owner_telegram_id);
CREATE INDEX IF NOT EXISTS idx_ads_scheduled ON advertisements (owner_telegram_id, publish_at) WHERE status = 'scheduled';

-- Automatic selection: new matching posts go to the user's groups right after publication
ALTER TABLE users ADD COLUMN IF NOT EXISTS auto_since TIMESTAMPTZ;

-- Every group the bot is in, linked or not: "Обновить" in the bot links the ones where the user is an admin
CREATE TABLE IF NOT EXISTS bot_groups (
    group_id            BIGINT PRIMARY KEY,
    title               TEXT,
    added_by            BIGINT,
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Filters of selections: group_id NULL is the user's common filter, otherwise the group's own one
CREATE TABLE IF NOT EXISTS group_filters (
    id                  SERIAL PRIMARY KEY,
    owner_telegram_id   BIGINT NOT NULL REFERENCES users(telegram_id) ON DELETE CASCADE,
    group_id            BIGINT REFERENCES telegram_groups(group_id) ON DELETE CASCADE ON UPDATE CASCADE,
    category_id         INT NOT NULL REFERENCES categories(id) ON DELETE CASCADE,
    tag_ids             INT[] NOT NULL DEFAULT '{}',
    min_price           BIGINT,
    max_price           BIGINT,
    UNIQUE NULLS NOT DISTINCT (owner_telegram_id, group_id)
);

-- Replaced by group_filters before it was ever released
DROP TABLE IF EXISTS auto_filters;

-- Admins added by the owner in the bot: categories, logs, free posts, no pause between selections
CREATE TABLE IF NOT EXISTS admins (
    telegram_id         BIGINT PRIMARY KEY,
    added_by            BIGINT,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Payments in Telegram Stars. ad_id has no foreign key: the record must outlive a deleted post
CREATE TABLE IF NOT EXISTS payments (
    id                  SERIAL PRIMARY KEY,
    user_id             BIGINT NOT NULL,
    stars               INT NOT NULL CHECK (stars > 0),
    draft               JSONB NOT NULL,
    status              TEXT NOT NULL DEFAULT 'pending'
                        CHECK (status IN ('pending', 'paid', 'done', 'refunding', 'refunded')),
    charge_id           TEXT UNIQUE,
    ad_id               INT,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_payments_ad ON payments (ad_id);

-- Settings the owner changed in the bot, they win over .env
CREATE TABLE IF NOT EXISTS settings (
    key                 TEXT PRIMARY KEY,
    value               TEXT NOT NULL
);

-- Added later: the channel the post was published to (NULL for old posts: CHANNEL from .env)
ALTER TABLE advertisements ADD COLUMN IF NOT EXISTS channel_id BIGINT;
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
