import logging

from asyncpg import exceptions

from app.db.pool import db

log = logging.getLogger(__name__)


async def create_tables() -> None:
    log.info("[DB] Initializing database tables...")
    pool = await db.get_pool()

    async with pool.acquire() as conn:
        try:
            async with conn.transaction():
                # Creating table users
                await conn.execute(
                    """
                    CREATE TABLE users (
                        id              BIGSERIAL PRIMARY KEY,
                        telegram_id     BIGINT UNIQUE NOT NULL,
                        username        TEXT,
                        first_name      TEXT,
                        role            TEXT NOT NULL DEFAULT 'user',
                        created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
                    );
                    """
                )

                # Creating table categories
                await conn.execute(
                    """
                    CREATE TABLE categories (
                        id SERIAL PRIMARY KEY,
                        name TEXT NOT NULL UNIQUE,
                        is_active BOOLEAN NOT NULL DEFAULT TRUE,
                        created_at TIMESTAMP NOT NULL DEFAULT NOW()
                    );
                    """
                )

                # Creating table tags (for categories)
                await conn.execute(
                    """
                    CREATE TABLE tags (
                        id SERIAL PRIMARY KEY,
                        category_id INT NOT NULL REFERENCES categories(id) ON DELETE CASCADE,
                        name TEXT NOT NULL,
                        created_at TIMESTAMP NOT NULL DEFAULT NOW(),
                        UNIQUE (category_id, name)
                    );
                    """
                )

                # Creating table advertisements
                await conn.execute(
                    """
                    CREATE TABLE advertisements (
                        id SERIAL PRIMARY KEY,
                        user_id BIGINT NOT NULL REFERENCES users(telegram_id),
                        category_id INT NOT NULL REFERENCES categories(id),
                        title TEXT NOT NULL,
                        description TEXT,
                        price NUMERIC NOT NULL CHECK (price > 0),
                        currency TEXT NOT NULL DEFAULT 'RUB',
                        status TEXT NOT NULL CHECK (status IN ('pending', 'active', 'expired')),
                        publish_at TIMESTAMP NOT NULL,
                        expires_at TIMESTAMP NOT NULL,
                        created_at TIMESTAMP NOT NULL DEFAULT NOW()
                    );
                    """
                )

                # Creating table ad_tags
                await conn.execute(
                    """
                    CREATE TABLE ad_tags (
                        ad_id INT NOT NULL REFERENCES advertisements(id) ON DELETE CASCADE,
                        tag_id INT NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
                        PRIMARY KEY (ad_id, tag_id)
                    );
                    """
                )

                # Creating table ad_media
                await conn.execute(
                    """
                    CREATE TABLE ad_media (
                        id          BIGSERIAL PRIMARY KEY,
                        ad_id       BIGINT NOT NULL REFERENCES advertisements(id) ON DELETE CASCADE,
                        file_id     TEXT NOT NULL,
                        media_type  TEXT NOT NULL, -- photo | video
                        position    INT NOT NULL DEFAULT 0
                    );
                    """
                )

                # Creating table groups
                await conn.execute(
                    """
                    CREATE TABLE groups (
                        id BIGSERIAL PRIMARY KEY,
                        telegram_chat_id BIGINT UNIQUE NOT NULL,
                        title TEXT,
                        owner_user_id BIGINT REFERENCES users(telegram_id),
                        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
                    );
                    """
                )

                # Creating table history_requests
                await conn.execute(
                    """
                    CREATE TABLE history_requests (
                        id BIGSERIAL PRIMARY KEY,
                        group_id BIGINT NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
                        requested_at TIMESTAMP NOT NULL DEFAULT NOW()
                    );
                    """
                )

                # Creating table group_filters
                await conn.execute(
                    """
                    CREATE TABLE group_filters (
                        group_id BIGINT NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
                        category_id INT NOT NULL REFERENCES categories(id) ON DELETE CASCADE,
                        tag_id INT NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
                        PRIMARY KEY (group_id, category_id, tag_id)
                    );
                    """
                )

                # Creating table payments (not used)
                await conn.execute(
                    """
                    CREATE TABLE payments (
                        id          BIGSERIAL PRIMARY KEY,
                        user_id     BIGINT REFERENCES users(telegram_id),
                        ad_id       BIGINT REFERENCES advertisements(id),
                        amount      NUMERIC(12,2),
                        status      TEXT,
                        provider    TEXT,
                        created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
                    );
                    """
                )

                # Creating indexes
                await conn.execute("CREATE INDEX idx_ads_status ON advertisements(status);")
                await conn.execute("CREATE INDEX idx_ads_category ON advertisements(category_id);")
                await conn.execute("CREATE INDEX idx_ads_created ON advertisements (created_at DESC);")
                await conn.execute("CREATE INDEX idx_ads_category_price ON advertisements (category_id, price);")
                await conn.execute("CREATE INDEX idx_ads_status_expires ON advertisements (status, expires_at);")
                await conn.execute("CREATE INDEX idx_ad_tags_ad ON ad_tags (ad_id, tag_id);")
                await conn.execute("CREATE INDEX idx_group_filters_group ON group_filters (group_id, category_id, tag_id);")
                await conn.execute("CREATE INDEX idx_ads_active_category_price ON advertisements (category_id, price) WHERE status = 'active';")

        except exceptions.PostgresError as err:
            log.critical(f"[DB] Tables are not created, so the bot is stopped! Error - {err}")
            raise err
        else:
            log.info("[DB] All tables have been created in the database!")
