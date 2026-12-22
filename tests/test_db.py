"""
SQL tests against a real PostgreSQL. They run only when TEST_POSTGRES_URL is set
(CI starts a PostgreSQL service for them). The database is wiped before each test.
"""
import asyncio
import os
from datetime import datetime, timedelta, timezone

import pytest

from app.db import ads, categories, filters, groups, tags as tags_db, users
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
    assert await ads.mark_published(ad_id, -1001, [100 + ad_id], NOW + timedelta(days=days))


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


def test_many_waiting_posts_and_cancel():
    async def scenario():
        auto = await categories.create_category("Авто")
        ad_id = await _post(10, auto, 1000, new_tags=["красное", "седан"], media=[("photo", "p1"), ("video", "v1")])
        second = await _post(10, auto, 2000, new_tags=["красное"])  # no limit on waiting posts

        ad = await ads.get_ad(ad_id)
        assert ad["status"] == "scheduled"
        assert ad["tags"] == ["красное", "седан"]
        assert ad["media"] == [("photo", "p1"), ("video", "v1")]
        assert await ads.count_scheduled_ads(10) == 2
        assert [a["id"] for a in await ads.get_scheduled_ads(10, 1, 5)] == [second]

        later = NOW + timedelta(hours=5)
        assert not await ads.reschedule_ad(ad_id, 999, later)  # someone else's post
        assert await ads.reschedule_ad(ad_id, 10, later)
        assert [a["id"] for a in await ads.get_scheduled_ads(10)] == [second, ad_id]

        assert not await ads.cancel_scheduled_ad(ad_id, 999)
        assert await ads.cancel_scheduled_ad(ad_id, 10)
        assert await ads.get_ad(ad_id) is None

        await _publish(second)
        assert not await ads.cancel_scheduled_ad(second, 10)  # already published
        assert not await ads.reschedule_ad(second, 10, later)

        await _post(10, auto, 1, new_tags=["красное"])
        with pytest.raises(ads.TooManyWaitingPosts):
            await ads.create_scheduled_ad(10, auto, "Продаю машину", 1, NOW, [], [], [], max_waiting=1)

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


def test_groups_filters_and_migration():
    async def scenario():
        auto = await categories.create_category("Авто")
        await users.upsert_user(7, "u", "U")
        await users.upsert_user(8, "v", "V")
        assert await groups.link_group(7, -1001, "Первая") is None
        await groups.link_group(7, -1002, "Вторая")  # many groups per user
        assert [g["group_id"] for g in await groups.get_user_groups(7)] == [-1002, -1001]  # by title

        await filters.save_filter(7, None, auto, [], None, 100)
        await filters.save_filter(7, None, auto, [], None, 200)  # replaces the common filter
        await filters.save_filter(7, -1002, auto, [], 50, None)
        assert (await filters.get_effective_filter(7, -1001))["max_price"] == 200
        assert (await filters.get_effective_filter(7, -1002))["min_price"] == 50
        assert await filters.get_own_filter_group_ids(7) == {-1002}

        await groups.remember_bot_group(-1002, "Вторая", 7)
        await groups.remember_bot_group(-1003, "Вторая", None)  # the new supergroup was seen first
        await groups.migrate_group(-1002, -1003)
        assert (await groups.get_group(-1003))["owner_telegram_id"] == 7
        assert (await filters.get_filter(7, -1003))["min_price"] == 50

        # Another admin takes the group: the old owner is returned, their filter for it is dropped
        assert await groups.link_group(8, -1003, "Вторая") == 7
        assert await filters.get_filter(7, -1003) is None
        assert [g["group_id"] for g in await groups.get_user_groups(8)] == [-1003]

        assert not await groups.unlink_group(-1001, 8)  # not theirs
        assert await groups.unlink_group(-1001, 7)
        assert await groups.get_user_groups(7) == []

        await groups.remember_bot_group(-2001, "Новая", 7)
        assert [g["group_id"] for g in await groups.get_unlinked_bot_groups()] == [-2001]

    run(scenario)
