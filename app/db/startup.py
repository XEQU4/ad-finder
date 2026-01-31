import logging

log = logging.getLogger(__name__)


async def add_default_variables(config, db) -> list:
    owner_id = config.OWNER

    pool = await db.get_pool()

    async with pool.acquire() as conn:
        async with conn.transaction():
            records_users = await conn.fetch(
                """
                SELECT telegram_id 
                FROM users
                WHERE role = 'owner';
                """
            )
            records_users = [dict(record_user)['telegram_id'] for record_user in records_users]

            if not records_users:
                await conn.execute(
                    """
                    INSERT INTO users (
                        telegram_id, role
                    )
                    VALUES (
                        $1, $2
                    );
                    """,
                    owner_id, 'owner'
                )

                log.info(f"[DB] Inserted owner: id={owner_id}")
