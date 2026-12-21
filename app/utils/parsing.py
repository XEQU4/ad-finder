"""Parsing and formatting of what users type: prices, tags, dates."""
import re
from datetime import datetime, timedelta, tzinfo

TAG_MIN_LEN = 2
TAG_MAX_LEN = 30
MAX_PRICE = 1_000_000_000_000

_PRICE_JUNK_RE = re.compile(r"[\s_'’.,]|руб(лей|ля|ль)?\.?|р\.?$|₽", re.IGNORECASE)
_TAG_SPLIT_RE = re.compile(r"[\s,;#]+")
_TAG_BAD_CHARS_RE = re.compile(r"[^\w]+")


def parse_price(text: str) -> int | None:
    """
    "150000", "1 500 000", "150 000 ₽", "2000руб" -> int. Returns None for anything else.
    """
    cleaned = _PRICE_JUNK_RE.sub("", text.strip())
    if not cleaned.isdigit():
        return None

    price = int(cleaned)
    return price if 0 < price <= MAX_PRICE else None


def parse_price_range(text: str) -> tuple[int | None, int | None] | None:
    """
    Price range for filtering:
        "100000-500000", "100 000 - 500 000"  -> (100000, 500000)
        "до 1000000", "<1000000"             -> (None, 1000000)
        "от 50000", ">50000"                 -> (50000, None)
        "500000"                             -> (None, 500000)

    Returns None if the text is not a range.
    """
    text = text.strip().lower()

    for prefix in ("до", "<"):
        if text.startswith(prefix):
            high = parse_price(text[len(prefix):])
            return (None, high) if high else None

    for prefix in ("от", ">"):
        if text.startswith(prefix):
            rest = text[len(prefix):]
            # "от 100 до 500"
            if " до " in f" {rest} ":
                low_text, high_text = re.split(r"\s+до\s+", rest.strip(), maxsplit=1)
                low, high = parse_price(low_text), parse_price(high_text)
                if low and high and low <= high:
                    return low, high
                return None
            low = parse_price(rest)
            return (low, None) if low else None

    parts = re.split(r"\s*[-–—]\s*", text, maxsplit=1)
    if len(parts) == 2:
        low, high = parse_price(parts[0]), parse_price(parts[1])
        if low and high and low <= high:
            return low, high
        return None

    high = parse_price(text)
    return (None, high) if high else None


def format_price(price: int) -> str:
    """1500000 -> '1 500 000 ₽' (with narrow no-break spaces)."""
    return f"{price:,}".replace(",", " ") + " ₽"


def format_price_range(low: int | None, high: int | None) -> str:
    if low and high:
        return f"от {format_price(low)} до {format_price(high)}"
    if low:
        return f"от {format_price(low)}"
    if high:
        return f"до {format_price(high)}"
    return "любая"


def normalize_tag(text: str) -> str | None:
    """
    Make a tag usable as a Telegram hashtag: "#Красное  авто" -> "красное_авто".
    Returns None if nothing sensible is left.
    """
    tag = _TAG_BAD_CHARS_RE.sub("_", text.strip().lstrip("#").lower()).strip("_")
    tag = re.sub(r"_+", "_", tag)

    if not (TAG_MIN_LEN <= len(tag) <= TAG_MAX_LEN) or tag.isdigit():
        return None
    return tag


def parse_tags_input(text: str) -> tuple[list[str], list[str]]:
    """
    Split user input "#красное легковое, левый_руль" into normalized tags, like hashtags: a tag of
    two words is written with "_".

    :return: (valid unique tags in input order, rejected raw parts)
    """
    tags: list[str] = []
    rejected: list[str] = []

    for part in _TAG_SPLIT_RE.split(text):
        if not part.strip():
            continue
        tag = normalize_tag(part)
        if tag is None:
            rejected.append(part.strip())
        elif tag not in tags:
            tags.append(tag)

    return tags, rejected


def parse_publish_time(text: str, now: datetime, tz: tzinfo) -> datetime | None:
    """
    Parse a publication time typed by the user in the bot's time zone.

    Accepted: "18:30" (today, or tomorrow if already past), "25.12 18:30", "25.12.2026 18:30".
    Returns an aware datetime or None if the text is not a date.
    """
    text = " ".join(text.strip().split())
    local_now = now.astimezone(tz)

    for fmt in ("%d.%m.%Y %H:%M", "%d.%m.%y %H:%M"):
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=tz)
        except ValueError:
            pass

    try:
        parsed = datetime.strptime(f"{text} {local_now.year}", "%d.%m %H:%M %Y").replace(tzinfo=tz)
    except ValueError:
        pass
    else:
        # "05.01 10:00" typed in late December means next year
        if parsed < local_now - timedelta(days=1):
            parsed = parsed.replace(year=parsed.year + 1)
        return parsed

    try:
        clock = datetime.strptime(text, "%H:%M")
    except ValueError:
        return None

    parsed = local_now.replace(hour=clock.hour, minute=clock.minute, second=0, microsecond=0)
    if parsed <= local_now:
        parsed += timedelta(days=1)
    return parsed


def parse_days(text: str, max_days: int) -> int | None:
    """"10", "10 дней", "10 дн." -> 10. Returns None if it is not a number from 1 to max_days."""
    match = re.fullmatch(r"([0-9]{1,4})\s*(?:д|дн|день|дня|дней)?\.?", text.strip().lower())
    days = int(match.group(1)) if match else 0
    return days if 1 <= days <= max_days else None


def format_dt(dt: datetime, tz: tzinfo) -> str:
    local = dt.astimezone(tz)
    label = "МСК" if getattr(tz, "key", "") == "Europe/Moscow" else local.strftime("UTC%z")
    return f"{local:%d.%m.%Y %H:%M} {label}"


def paginate(items: list, page: int, per_page: int) -> tuple[list, int, int]:
    """
    :return: (items of the page, the page number clamped to the valid range, number of pages)
    """
    pages = max(1, -(-len(items) // per_page))
    page = page % pages
    start = page * per_page
    return items[start:start + per_page], page, pages
