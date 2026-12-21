"""
Payments in Telegram Stars.

Statuses: pending (invoice sent) -> paid (money received) -> done (the post is created).
A refund goes through refunding -> refunded, so one interrupted by a restart is finished later.
"""
import json

from app.db.pool import db


def _payment(row) -> dict | None:
    return {**dict(row), "draft": json.loads(row["draft"])} if row else None


async def create_payment(user_id: int, stars: int, draft: dict) -> int:
    pool = await db.get_pool()
    return await pool.fetchval(
        "INSERT INTO payments (user_id, stars, draft) VALUES ($1, $2, $3::jsonb) RETURNING id;",
        user_id,
        stars,
        json.dumps(draft, ensure_ascii=False),
    )


async def get_payment(payment_id: int) -> dict | None:
    pool = await db.get_pool()
    return _payment(await pool.fetchrow("SELECT * FROM payments WHERE id = $1;", payment_id))


async def get_payments_by_status(status: str) -> list[dict]:
    pool = await db.get_pool()
    rows = await pool.fetch("SELECT * FROM payments WHERE status = $1 ORDER BY id;", status)
    return [_payment(row) for row in rows]


async def get_refund_for_ad(ad_id: int) -> dict | None:
    """The payment that has to be returned because its post was deleted before publication."""
    pool = await db.get_pool()
    return _payment(await pool.fetchrow(
        "SELECT * FROM payments WHERE ad_id = $1 AND status = 'refunding';", ad_id,
    ))


async def mark_paid(payment_id: int, user_id: int, charge_id: str) -> dict | None:
    """:return: the payment, or None if it is not waiting for money (already paid, unknown, someone else's)."""
    pool = await db.get_pool()
    return _payment(await pool.fetchrow(
        """
        UPDATE payments SET status = 'paid', charge_id = $3
        WHERE id = $1 AND user_id = $2 AND status = 'pending'
        RETURNING *;
        """,
        payment_id,
        user_id,
        charge_id,
    ))


async def begin_refund(payment_id: int) -> dict | None:
    """Give up on creating a post for this payment. None if it is not waiting for a post anymore."""
    pool = await db.get_pool()
    return _payment(await pool.fetchrow(
        "UPDATE payments SET status = 'refunding' WHERE id = $1 AND status = 'paid' RETURNING *;",
        payment_id,
    ))


async def mark_refunded(payment_id: int) -> None:
    pool = await db.get_pool()
    await pool.execute("UPDATE payments SET status = 'refunded' WHERE id = $1;", payment_id)
