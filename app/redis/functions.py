import logging

from app.redis.redis_client import redis_client

log = logging.getLogger(__name__)


async def set_redis_value(key: str, value: str, timeout: int = None) -> None:
    """
    Set or update a key in Redis.

    :param key: The key name.
    :param value: The value to store.
    :param timeout: Optional expiration time in seconds.
    """
    await redis_client.set(name=key, value=value, ex=timeout)
    log.debug(f"[REDIS] Key set/updated: key: {key} | value: {value} | timeout: {timeout}")


async def del_redis_key(keys: list[str]) -> None:
    """
    Delete one or more keys from Redis.

    :param keys: A list of keys to delete.
    """
    await redis_client.delete(*keys)
    log.debug(f"[REDIS] Keys deleted: keys: {keys}")


async def get_redis_value(keys: list[str] | str) -> list[str] | str | None:
    """
    Retrieve one or more values from Redis.

    :param keys: A single key (str) or list of keys (list[str]).
    :return:
        - If a single key is provided:
            Returns the value as a string, or None if the key does not exist.
        - If multiple keys are provided:
            Returns a list of values in the same order as the keys.
            If at least one key exists, the list may contain `None` for missing keys.
            If all keys are missing, returns None.

    Example:
        >> await get_redis_value("user:1")\n
        "Alice"

        >> await get_redis_value(["user:1", "user:2"])\n
        ["Alice", "Bob"]

        >> await get_redis_value(["user:1", "missing:2"])\n
        ["Alice", None]

        >> await get_redis_value(["missing:1", "missing:2"])\n
        None
    """
    if isinstance(keys, list):
        values = await redis_client.mget(*keys)
        log.debug(f"[REDIS] Keys retrieved: {keys} -> {values if any(v is not None for v in values) else None}")
        return values if any(v is not None for v in values) else None
    else:
        value = await redis_client.get(keys)
        log.debug(f"[REDIS] Key retrieved: {keys} -> {value if value is not None else None}")
        return value if value is not None else None


# Photos and videos of a post being created. A Redis list instead of FSM data: the messages of an album
# arrive at the same moment and are handled concurrently, so FSM read-modify-write would lose some of them.
MEDIA_TTL = 2 * 60 * 60


def _media_key(user_id: int) -> str:
    return f"ad_media:{user_id}"


async def push_media(user_id: int, media_type: str, file_id: str, limit: int) -> bool:
    """Add a photo/video to the draft. Returns False if the draft already has `limit` items."""
    key = _media_key(user_id)
    length = await redis_client.rpush(key, f"{media_type}:{file_id}")
    await redis_client.expire(key, MEDIA_TTL)

    if length > limit:
        await redis_client.ltrim(key, 0, limit - 1)
        return False
    return True


async def take_media(user_id: int) -> list[tuple[str, str]]:
    """Return the draft's media as [(media_type, file_id), ...] and forget them."""
    key = _media_key(user_id)
    items = await redis_client.lrange(key, 0, -1)
    await redis_client.delete(key)
    return [tuple(item.split(":", 1)) for item in items]


async def clear_media(user_id: int) -> None:
    """Forget the draft's photos, videos and caption."""
    await redis_client.delete(_media_key(user_id), _caption_key(user_id))


async def forget_everything() -> None:
    """Drafts, dialogs and pauses of all users: the bot starts over with a new owner."""
    for pattern in ("ad_media:*", "ad_caption:*", "select_cooldown:*", "screen_msgs:*", "auto_failed:*", "fsm:*"):
        async for key in redis_client.scan_iter(match=pattern, count=500):
            await redis_client.delete(key)


async def first_time(key: str, ttl: int) -> bool:
    """True only for the first call with this key within `ttl` seconds."""
    return bool(await redis_client.set(key, 1, ex=ttl, nx=True))


def _caption_key(user_id: int) -> str:
    return f"ad_caption:{user_id}"


async def keep_caption(user_id: int, text: str) -> None:
    """The first caption of the draft's photos becomes the post text (an album may have it on any item)."""
    await redis_client.set(_caption_key(user_id), text, ex=MEDIA_TTL, nx=True)


async def take_caption(user_id: int) -> str | None:
    key = _caption_key(user_id)
    text = await redis_client.get(key)
    await redis_client.delete(key)
    return text


def _cooldown_key(user_id: int) -> str:
    return f"select_cooldown:{user_id}"


async def start_cooldown(user_id: int, until: str, seconds: int) -> None:
    await redis_client.set(_cooldown_key(user_id), until, ex=seconds)


async def cooldown_until(user_id: int) -> str | None:
    """ISO time when the user can make the next selection, or None if they can now."""
    return await redis_client.get(_cooldown_key(user_id))


async def reset_cooldown(user_id: int) -> None:
    await redis_client.delete(_cooldown_key(user_id))


def _screen_key(user_id: int) -> str:
    return f"screen_msgs:{user_id}"


async def remember_screen(user_id: int, message_ids: list[int]) -> None:
    """Messages of a screen made of several messages (e.g. post cards): deleted when the user moves on."""
    key = _screen_key(user_id)
    for message_id in message_ids:
        await redis_client.rpush(key, message_id)
    await redis_client.expire(key, 48 * 60 * 60)


async def take_screen(user_id: int) -> list[int]:
    key = _screen_key(user_id)
    ids = await redis_client.lrange(key, 0, -1)
    await redis_client.delete(key)
    return [int(message_id) for message_id in ids]
