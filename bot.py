import asyncio
import logging
import sys

from app.config import config
from app.db.create_tables import create_tables
from app.db.health import check_connection
from app.db.pool import db
from app.db.startup import add_default_variables
from app.dispatcher import bot, dp
from app.handlers.connect_routers import connect_routers
from app.logging_setup import init_logging
from app.middlewares.logger_middlewares import LoggerMiddleware
from app.redis.init_redis import storage
from app.redis.redis_client import redis_client
from app.scheduler.startup import scheduler, start_scheduler

# Initializing the Logger
init_logging()
log = logging.getLogger(__name__)


async def main() -> None:
    try:
        # Initializing the database
        try:
            await db.connect()

            if not await check_connection():
                raise RuntimeError("Database is not available")

            await create_tables()
            await add_default_variables(config, db)
        except BaseException as e:
            log.critical("DATA BASE IS NOT CONNECTED, SO PROCESS WILL BE STOPPED!")
            raise e
        log.info("DATA BASE IS SUCCESSFUL CONNECTED!")

        # Skipping all accumulated updates
        await bot.delete_webhook(drop_pending_updates=True)

        # Adding middlewares
        dp.update.outer_middleware(LoggerMiddleware())
        log.info("ALL MIDDLEWARES ARE CONNECTED.")

        # Connecting routers to the dispatcher
        await connect_routers(dp)
        log.info("ALL ROUTERS ARE CONNECTED.")

        # Start the scheduler
        await start_scheduler()

        log.info("BOT IS STARTED!")

        # Run events dispatching
        await dp.start_polling(bot)

    finally:
        # Cleanup: close PostgreSQL, Redis, storage, and scheduler
        await db.disconnect()
        await storage.close()
        await redis_client.aclose()
        if scheduler and hasattr(scheduler, "shutdown") and callable(scheduler.shutdown):
            try:
                scheduler.shutdown()
            except Exception as e:
                log.warning(f"Scheduler shutdown skipped: {e}")
        log.info("✅ ALL RESOURCES CLEANED UP")


if __name__ == "__main__":
    try:
        asyncio.run(main())

    except KeyboardInterrupt:
        log.warning("BOT IS STOPPED!")
        sys.exit()

    except Exception:
        log.critical("BOT IS STOPPED!")
        raise
