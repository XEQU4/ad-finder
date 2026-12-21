"""The publication time chosen with buttons: −/+ a day, an hour, 10 minutes."""
from datetime import datetime, timedelta, timezone

from app.config import config
from app.utils.parsing import format_dt

MIN_AHEAD = timedelta(minutes=1)


def now() -> datetime:
    return datetime.now(timezone.utc)


def initial() -> datetime:
    """In a minute, rounded up to a whole minute."""
    moment = now() + MIN_AHEAD + timedelta(seconds=59)
    return moment.replace(second=0, microsecond=0)


def clamp(moment: datetime) -> datetime:
    return min(max(moment, now() + MIN_AHEAD), now() + timedelta(days=config.MAX_PUBLISH_DELAY_DAYS))


def shift(iso: str | None, minutes: int) -> datetime:
    current = datetime.fromisoformat(iso) if iso else initial()
    return clamp(current + timedelta(minutes=minutes)).replace(second=0, microsecond=0)


def picker_text(title: str, moment: datetime) -> str:
    return (
        f"{title}\n\n"
        f"🕓 <b>{format_dt(moment, config.TIMEZONE)}</b>\n\n"
        "Меняйте время кнопками или напишите его, например <code>25.12 18:30</code>. "
        f"Можно не позже чем через {config.MAX_PUBLISH_DELAY_DAYS} дн."
    )
