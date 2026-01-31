import asyncpg
from asyncpg import Pool

from app.config import config


class Database:
    def __init__(self, dsn: str):
        """
        :param dsn: postgres://user:password@host:port/dbname
        """
        self._dsn: str = dsn
        self._pool: Pool | None = None

    async def connect(self) -> None:
        """Create connection pool."""
        if self._pool is None:
            self._pool = await asyncpg.create_pool(dsn=self._dsn, min_size=1, max_size=10)

    async def disconnect(self) -> None:
        """Close connection pool."""
        if self._pool is not None:
            await self._pool.close()
            self._pool = None

    async def get_pool(self) -> Pool:
        """Return active pool."""
        if self._pool is None:
            raise RuntimeError("Database pool is not initialized")
        return self._pool


db = Database(config.POSTGRES_URL)
