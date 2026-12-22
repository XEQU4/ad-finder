"""Packs recent log files into a zip archive with tokens and passwords cut out."""
import io
import itertools
import re
import time
import zipfile
from collections.abc import Iterable, Iterator
from pathlib import Path
from urllib.parse import unquote, urlparse

from app.config import config

HIDDEN = "***"

_TIME_RE = re.compile(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d")
_TOKEN_RE = re.compile(r"\b\d{6,}:[A-Za-z0-9_-]{30,}")
_URL_PASSWORD_RE = re.compile(r"(://[^\s:/@]*:)[^\s/]+(?=@)")


def _secrets() -> list[str]:
    """Exact values from .env. Short passwords are skipped: they would cut out ordinary words."""
    values = {config.BOT_TOKEN, config.BOT_TOKEN.split(":")[-1]}
    for url in (config.POSTGRES_URL, config.REDIS_URL, config.REDIS_URL_SCHEDULER):
        password = urlparse(url).password or ""
        values |= {password, unquote(password)}
    return sorted((v for v in values if len(v) >= 8 and v != "postgres"), key=len, reverse=True)


def redact(text: str, secrets: Iterable[str]) -> str:
    for secret in secrets:
        text = text.replace(secret, HIDDEN)
    text = _TOKEN_RE.sub(HIDDEN, text)
    return _URL_PASSWORD_RE.sub(rf"\g<1>{HIDDEN}", text)


def _own_lines(source: Iterable[str]) -> Iterator[str]:
    """Lines written since the bot got its present owner: a new owner must not see the previous one's logs."""
    lines = iter(source)
    if config.LOGS_SINCE:
        since = config.LOGS_SINCE.strftime("%Y-%m-%d %H:%M:%S")
        lines = itertools.dropwhile(lambda line: not (_TIME_RE.match(line) and line[:19] >= since), lines)
    return lines


def build_log_archive(days: int, logs_dir: Path, pattern: str = "*.log") -> bytes | None:
    """
    Zip the log files written to within the last `days` days (whole files: there is one per day).

    :return: the archive, or None if there is nothing to send.
    """
    since = time.time() - days * 24 * 60 * 60
    if config.LOGS_SINCE:
        since = max(since, config.LOGS_SINCE.timestamp())
    files = [f for f in sorted(logs_dir.glob(pattern)) if f.stat().st_size and f.stat().st_mtime >= since]
    if not files:
        return None

    secrets = _secrets()
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for file in files:
            with file.open(encoding="utf-8", errors="replace") as source, archive.open(file.name, "w") as target:
                for line in _own_lines(source):
                    target.write(redact(line, secrets).encode("utf-8"))
    return buffer.getvalue()
