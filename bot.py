import asyncio
import logging
import sys

from aiogram.types import BotCommandScopeAllPrivateChats

from app.config import config
from app.db.create_tables import create_tables
from app.db.health import check_connection
from app.db.pool import db
from app.db.users import ensure_owner
from app.dispatcher import bot, dp
from app.handlers.connect_routers import connect_routers
from app.logging_setup import init_logging
from app.middlewares.group_seen import GroupSeenMiddleware
from app.middlewares.logger_middlewares import LoggerMiddleware
from app.redis.init_redis import storage
from app.redis.redis_client import redis_client
from app.scheduler.ad_publish import restore_jobs
from app.scheduler.startup import scheduler, start_scheduler
from app.services.auto_delivery import restore_deliveries
from app.services.channel import load_channel
from app.services.ownership import load_owner
from app.services.payments import restore_payments
from app.services.roles import seed_admins
from app.services.support import seed_support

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
            await load_owner()
            await ensure_owner(config.OWNER)
            await seed_admins()
            await seed_support()
            await load_channel()
        except BaseException:
            log.critical("DATA BASE IS NOT CONNECTED, SO PROCESS WILL BE STOPPED!")
            raise
        log.info("DATA BASE IS SUCCESSFULLY CONNECTED!")

        # Updates accumulated while the bot was down are handled too: there may be payments among them
        await bot.delete_webhook()
        await bot.set_my_commands(config.DEFAULT_BOT_COMMANDS, scope=BotCommandScopeAllPrivateChats())

        # Adding middlewares
        dp.update.outer_middleware(LoggerMiddleware())
        dp.message.outer_middleware(GroupSeenMiddleware())
        log.info("ALL MIDDLEWARES ARE CONNECTED.")

        # Connecting routers to the dispatcher
        await connect_routers(dp)
        log.info("ALL ROUTERS ARE CONNECTED.")

        # Start the scheduler and make sure every post has its publication/expiry job
        await start_scheduler()
        await restore_jobs()
        await restore_payments(bot)
        await restore_deliveries(bot)

        log.info("BOT IS STARTED!")

        # Run events dispatching (my_chat_member is needed to link groups)
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())

    finally:
        # Cleanup: close PostgreSQL, Redis, storage, and scheduler
        if scheduler.running:
            scheduler.shutdown(wait=False)
        await db.disconnect()
        await storage.close()
        await redis_client.aclose()
        await bot.session.close()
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
