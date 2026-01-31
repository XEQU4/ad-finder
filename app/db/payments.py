import logging
from typing import Optional

from app.db.pool import db

log = logging.getLogger(__name__)


async def create_payment(
    user_id: int,
    group_id: Optional[int],
    amount: int,
    currency: str = "KZT",
    provider: Optional[str] = None,
) -> int:
    pool = await db.get_pool()

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            INSERT INTO payments (
                user_id, group_id, amount, currency, status, provider
            )
            VALUES ($1, $2, $3, $4, 'pending', $5)
            RETURNING id;
            """,
            user_id,
            group_id,
            amount,
            currency,
            provider,
        )

    if not row:
        raise RuntimeError("Не удалось создать платёж")

    return int(row["id"])


async def mark_payment_paid(
    payment_id: int,
    provider_payment_id: str,
    period_days: int,
) -> bool:
    pool = await db.get_pool()

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            UPDATE payments
            SET
                status = 'paid',
                provider_payment_id = $2,
                period_days = $3,
                paid_at = NOW()
            WHERE id = $1
              AND status = 'pending'
            RETURNING id;
            """,
            payment_id,
            provider_payment_id,
            period_days,
        )

    return row is not None


async def mark_payment_failed(payment_id: int) -> bool:
    pool = await db.get_pool()

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            UPDATE payments
            SET status = 'failed'
            WHERE id = $1
              AND status = 'pending'
            RETURNING id;
            """,
            payment_id,
        )

    return row is not None


async def get_last_paid_payment(
    group_id: int,
) -> Optional[dict]:
    pool = await db.get_pool()

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT *
            FROM payments
            WHERE group_id = $1
              AND status = 'paid'
            ORDER BY paid_at DESC
            LIMIT 1;
            """,
            group_id,
        )

    return dict(row) if row else None



