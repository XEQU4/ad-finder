"""
SQL tests against a real PostgreSQL. They run only when TEST_POSTGRES_URL is set
(CI starts a PostgreSQL service for them). The database is wiped before each test.
"""
import asyncio
import os
from datetime import datetime, timedelta, timezone

import asyncpg
import pytest

from app.db import ads, categories, groups, tags as tags_db, users
from app.db.create_tables import create_tables
from app.db.pool import db

TEST_URL = os.getenv("TEST_POSTGRES_URL")
pytestmark = pytest.mark.skipif(not TEST_URL, reason="TEST_POSTGRES_URL is not set")

NOW = datetime.now(timezone.utc)


def run(scenario):
    async def wrapper():
        db._dsn = TEST_URL
        await db.connect()
        try:
            pool = await db.get_pool()
            await pool.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
            await create_tables()
            await create_tables()  # must be safe to run on every start
            return await scenario()
        finally:
            await db.disconnect()

    return asyncio.run(wrapper())


async def _post(owner: int, category_id: int, price: int, tag_ids=(), new_tags=(), media=()) -> int:
    await users.upsert_user(owner, "user", "User")
    return await ads.create_scheduled_ad(
        owner_telegram_id=owner,
        category_id=category_id,
        description="Продаю машину в хорошем состоянии",
        price=price,
        publish_at=NOW,
        tag_ids=list(tag_ids),
        new_tag_names=list(new_tags),
        media=list(media),
    )


async def _publish(ad_id: int, days: int = 7) -> None:
    assert await ads.mark_published(ad_id, [100 + ad_id], NOW + timedelta(days=days))


def test_categories_and_owner():
    async def scenario():
        await users.ensure_owner(1)
        await users.ensure_owner(2)  # OWNER changed in .env
        assert (await users.get_user(1))["role"] == "user"
        assert (await users.get_user(2))["role"] == "owner"

        auto = await categories.create_category("Авто")
        assert auto
        assert await categories.create_category("авто") is None  # case-insensitive duplicate
        await categories.create_category("Недвижимость")

        await categories.set_category_active(auto, False)
        assert [c["name"] for c in await categories.get_active_categories()] == ["Недвижимость"]
        assert len(await categories.get_all_categories()) == 2

    run(scenario)


def test_one_waiting_post_per_user_and_cancel():
    async def scenario():
        auto = await categories.create_category("Авто")
        ad_id = await _post(10, auto, 1000, new_tags=["красное", "седан"], media=[("photo", "p1"), ("video", "v1")])

        with pytest.raises(asyncpg.UniqueViolationError):
            await _post(10, auto, 2000, new_tags=["красное"])

        ad = await ads.get_ad(ad_id)
        assert ad["status"] == "scheduled"
        assert ad["tags"] == ["красное", "седан"]
        assert ad["media"] == [("photo", "p1"), ("video", "v1")]
        assert (await ads.get_scheduled_ad(10))["id"] == ad_id

        assert not await ads.cancel_scheduled_ad(ad_id, 999)  # someone else's post
        assert await ads.cancel_scheduled_ad(ad_id, 10)
        assert await ads.get_ad(ad_id) is None

        # Once the waiting post is gone, a new one can be created
        new_id = await _post(10, auto, 2000, new_tags=["красное"])
        await _publish(new_id)
        assert not await ads.cancel_scheduled_ad(new_id, 10)  # already published
        await _post(10, auto, 3000, new_tags=["красное"])  # a published post does not block a new one

    run(scenario)


def test_filtering_by_tags_price_and_sent_posts():
    async def scenario():
        auto = await categories.create_category("Авто")
        flats = await categories.create_category("Квартиры")

        red_sedan = await _post(1, auto, 900_000, new_tags=["красное", "седан"])
        await _publish(red_sedan)
        tags = {t["name"]: t["id"] for t in await tags_db.get_tags_by_category(auto)}

        red_suv = await _post(2, auto, 2_500_000, tag_ids=[tags["красное"]], new_tags=["внедорожник"])
        await _publish(red_suv)
        blue = await _post(3, auto, 500_000, new_tags=["синее"])
        await _publish(blue)
        waiting = await _post(4, auto, 100_000, tag_ids=[tags["красное"]])  # not published yet
        old = await _post(5, auto, 100_000, tag_ids=[tags["красное"]])
        await _publish(old, days=-1)  # already past its expiry
        flat = await _post(6, flats, 100_000, new_tags=["красное"])
        await _publish(flat)

        await users.upsert_user(50, "client", "Client")
        await groups.link_group(50, -100500, "Моя лента")

        async def find(tag_names=(), low=None, high=None, limit=20):
            return await ads.find_ads_for_group(-100500, auto, [tags[n] for n in tag_names], low, high, limit)

        assert set(await find()) == {red_sedan, red_suv, blue}
        assert set(await find(["красное"])) == {red_sedan, red_suv}
        assert await find(["красное", "седан"]) == [red_sedan]  # all chosen tags must be present
        assert await find(["красное"], high=1_000_000) == [red_sedan]
        assert await find(["красное"], low=1_000_000) == [red_suv]
        assert len(await find(limit=2)) == 2
        assert waiting not in await find() and old not in await find()

        await ads.mark_sent(-100500, red_sedan)
        assert await find(["красное"]) == [red_suv]  # not sent to the same group twice

        assert await ads.mark_expired(red_suv, owner_telegram_id=2)
        assert await find(["красное"]) == []

    run(scenario)


def test_user_group_is_replaced_and_migrated():
    async def scenario():
        await users.upsert_user(7, "u", "U")
        await groups.link_group(7, -1001, "Первая")
        await groups.link_group(7, -1002, "Вторая")  # one group per user

        assert (await groups.get_user_group(7))["group_id"] == -1002
        assert await groups.get_group(-1001) is None

        await groups.migrate_group(-1002, -1003)
        assert (await groups.get_user_group(7))["group_id"] == -1003

        assert await groups.unlink_group(-1003)
        assert await groups.get_user_group(7) is None

    run(scenario)
