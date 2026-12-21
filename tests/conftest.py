import os

# app.config reads these at import time; tests never contact Telegram, PostgreSQL or Redis.
os.environ.setdefault("OWNER", "1")
os.environ.setdefault("CHANNEL", "-1001234567890")
os.environ.setdefault("BOT_TOKEN", "123456:TEST-token")
os.environ.setdefault("POSTGRES_URL", "postgres://user:pass@localhost:5432/test")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")
os.environ.setdefault("REDIS_URL_SCHEDULER", "redis://localhost:6379/1")

# Limits from a local .env must not change what the tests expect: these are the defaults
for name in ("MAX_WAITING_POSTS", "MAX_GROUPS", "FILTER_COOLDOWN_MINUTES", "POST_PRICE_STARS", "ADMINS"):
    os.environ[name] = {"MAX_WAITING_POSTS": "1", "MAX_GROUPS": "0", "FILTER_COOLDOWN_MINUTES": "10"}.get(name, "")
