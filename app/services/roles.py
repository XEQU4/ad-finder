"""Who may do what: the owner from .env, and admins (from ADMINS in .env or added by the owner in the bot)."""
from app.config import config
from app.db.users import add_admin, is_admin_in_db


def is_owner(user_id: int) -> bool:
    return user_id == config.OWNER


async def is_admin(user_id: int) -> bool:
    """Admins post for free and have no limit on waiting posts; they also manage categories and get logs."""
    return is_owner(user_id) or await is_admin_in_db(user_id)


async def max_waiting_posts(user_id: int) -> int | None:
    """None: no limit (the owner and admins)."""
    return None if await is_admin(user_id) else config.MAX_WAITING_POSTS


async def max_groups(user_id: int) -> int | None:
    """None: no limit."""
    return None if await is_admin(user_id) else (config.MAX_GROUPS or None)


async def seed_admins() -> None:
    """ADMINS from .env are added on every start (the owner can remove them only from .env)."""
    for user_id in config.ADMINS - {config.OWNER}:
        await add_admin(user_id, None)
