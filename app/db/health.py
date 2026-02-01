import asyncpg

from app.db.pool import db


async def check_connection() -> bool:
    """
    Simple DB health check.
    Returns True if connection is alive.
    """
    pool = await db.get_pool()

    try:
        async with pool.acquire() as conn:
            await conn.execute("SELECT 1;")
        return True
    except (asyncpg.PostgresError, ConnectionError):
        return False

# @router.message(Command("health"))
# async def health_cmd(message: Message):
#     ok = await check_connection()
#     await message.answer("DB OK" if ok else "DB DOWN")

# Проверка связи с базой данных
