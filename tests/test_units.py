import asyncio
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest
from aiogram.exceptions import TelegramForbiddenError
from aiogram.methods import SendMediaGroup, SendMessage, SendPhoto, SendVideo

from app.config import config, normalize_chat_id
from app.keyboards.callbacks import CategoryCb, MyAdCb, OwnerCatCb, TagCb
from app.keyboards.owner_ikb import OwnerIKB
from app.keyboards.user_ikb import UserIKB
from app.services.posts import format_ad_text, message_link, send_ad, send_ads_to_group
from app.utils.parsing import (
    format_price,
    normalize_tag,
    paginate,
    parse_price,
    parse_price_range,
    parse_publish_time,
    parse_tags_input,
)
from tests.fakes import make_bot

MSK = ZoneInfo("Europe/Moscow")


@pytest.mark.parametrize("text, expected", [
    ("150000", 150000),
    ("1 500 000", 1500000),
    ("150 000 ₽", 150000),
    ("2000 руб.", 2000),
    ("0", None),
    ("-5", None),
    ("дорого", None),
    ("", None),
])
def test_parse_price(text, expected):
    assert parse_price(text) == expected


@pytest.mark.parametrize("text, expected", [
    ("100000-500000", (100000, 500000)),
    ("100 000 – 500 000", (100000, 500000)),
    ("до 1 000 000", (None, 1000000)),
    ("от 50000", (50000, None)),
    ("от 100 до 500", (100, 500)),
    ("500000", (None, 500000)),
    ("500-100", None),
    ("сколько угодно", None),
])
def test_parse_price_range(text, expected):
    assert parse_price_range(text) == expected


def test_tags_are_normalized_to_hashtags():
    assert normalize_tag("#Красное  авто") == "красное_авто"
    assert normalize_tag("б/у") == "б_у"
    assert normalize_tag("a") is None
    assert normalize_tag("2024") is None

    tags, rejected = parse_tags_input("красное, Легковое авто; #седан, красное, !")
    assert tags == ["красное", "легковое_авто", "седан"]
    assert rejected == ["!"]


def test_parse_publish_time():
    now = datetime(2026, 12, 30, 12, 0, tzinfo=timezone.utc)  # 15:00 in Moscow

    assert parse_publish_time("18:30", now, MSK) == datetime(2026, 12, 30, 18, 30, tzinfo=MSK)
    assert parse_publish_time("10:00", now, MSK) == datetime(2026, 12, 31, 10, 0, tzinfo=MSK)  # already past
    assert parse_publish_time("31.12 9:05", now, MSK) == datetime(2026, 12, 31, 9, 5, tzinfo=MSK)
    assert parse_publish_time("02.01 10:00", now, MSK) == datetime(2027, 1, 2, 10, 0, tzinfo=MSK)  # next year
    assert parse_publish_time("02.01.2027 10:00", now, MSK) == datetime(2027, 1, 2, 10, 0, tzinfo=MSK)
    assert parse_publish_time("завтра", now, MSK) is None


def test_paginate_wraps_around():
    items = list(range(20))
    assert paginate(items, 0, 8) == (list(range(8)), 0, 3)
    assert paginate(items, 2, 8) == ([16, 17, 18, 19], 2, 3)
    assert paginate(items, -1, 8)[1] == 2  # "◀️" on the first page goes to the last one
    assert paginate([], 0, 8) == ([], 0, 1)


def test_chat_id_normalization():
    assert normalize_chat_id("1234567890") == -1001234567890
    assert normalize_chat_id("-1234567890") == -1001234567890
    assert normalize_chat_id("-1001234567890") == -1001234567890
    assert normalize_chat_id("@my_channel") == "@my_channel"
    with pytest.raises(ValueError):
        normalize_chat_id("my_channel")


def test_config_defaults_match_the_brief():
    assert config.CHANNEL == -1001234567890
    assert (config.AD_ACTIVE_DAYS, config.MAX_PUBLISH_DELAY_DAYS) == (7, 7)
    assert (config.FILTER_LIMIT, config.FILTER_COOLDOWN_HOURS) == (20, 24)
    assert (config.MAX_TAGS, config.MAX_NEW_TAGS, config.MAX_MEDIA) == (10, 5, 10)


def test_callback_data_fits_telegram_limit():
    for data in (
        CategoryCb(flow="flt", category_id=2_147_483_647),
        TagCb(flow="ad", tag_id=2_147_483_647, page=999),
        MyAdCb(action="cancel_ok", ad_id=2_147_483_647),
        OwnerCatCb(action="toggle", category_id=2_147_483_647, page=999),
    ):
        assert len(data.pack().encode()) <= 64


def test_keyboards_build():
    tags = [{"id": i, "name": f"тег{i}"} for i in range(30)]
    markup = UserIKB.tags(tags, {1, 2}, "ad", page=1, allow_new=True)
    texts = [b.text for row in markup.inline_keyboard for b in row]
    assert "✅ тег1" not in texts and "тег12" in texts and "2/3" in texts
    assert "➕ Новые теги" in texts

    owner_texts = [b.text for row in UserIKB.start_menu(is_owner=True).inline_keyboard for b in row]
    user_texts = [b.text for row in UserIKB.start_menu().inline_keyboard for b in row]
    assert "🗃 Управление категориями" in owner_texts and "🗃 Управление категориями" not in user_texts

    categories = [{"id": 1, "name": "Авто", "is_active": True}, {"id": 2, "name": "Дом", "is_active": False}]
    owner_cats = [b.text for row in OwnerIKB.categories_menu(categories).inline_keyboard for b in row]
    assert owner_cats[:2] == ["🟢 Авто", "🔴 Дом"]


AD = {
    "description": "Продам <авто> & прицеп",
    "price": 1500000,
    "category_name": "Авто",
    "tags": ["красное", "седан"],
    "status": "active",
}


def test_ad_text_is_escaped_and_has_hashtags():
    text = format_ad_text(AD)
    assert "Продам &lt;авто&gt; &amp; прицеп" in text
    assert format_price(1500000) in text
    assert text.endswith("#красное #седан")


def test_message_link():
    assert message_link(-1001234567890, 5) == "https://t.me/c/1234567890/5"
    assert message_link("@my_channel", 5) == "https://t.me/my_channel/5"
    assert message_link(-12345, 5) is None


def test_send_ad_picks_the_right_method():
    bot, session = make_bot()

    async def scenario():
        await send_ad(bot, -100, {**AD, "media": []})
        await send_ad(bot, -100, {**AD, "media": [("photo", "p")]})
        await send_ad(bot, -100, {**AD, "media": [("video", "v")]})
        await send_ad(bot, -100, {**AD, "media": [("photo", "p"), ("video", "v")]})

    asyncio.run(scenario())
    assert [type(r) for r in session.requests] == [SendMessage, SendPhoto, SendVideo, SendMediaGroup]
    album = session.requests[-1]
    assert album.media[0].caption == format_ad_text(AD) and album.media[1].caption is None


def test_send_ads_to_group_skips_inactive_and_stops_on_error():
    bot, session = make_bot()
    ads = {1: {**AD, "media": []}, 2: {**AD, "status": "expired", "media": []}, 3: {**AD, "media": []}}
    marked = []

    async def get_ad(ad_id):
        return ads.get(ad_id)

    async def mark_sent(group_id, ad_id):
        marked.append(ad_id)

    sent, error = asyncio.run(send_ads_to_group(bot, -100, [1, 2, 3, 4], get_ad, mark_sent, delay=0))
    assert (sent, error, marked) == (2, None, [1, 3])

    async def kicked(*args, **kwargs):
        raise TelegramForbiddenError(method=SendMessage(chat_id=-100, text="x"), message="bot was kicked")

    session.make_request = kicked
    sent, error = asyncio.run(send_ads_to_group(bot, -100, [1, 3], get_ad, mark_sent, delay=0))
    assert sent == 0 and "kicked" in error
