"""
End-to-end run of the bot: real updates go through the aiogram dispatcher and the routers,
PostgreSQL is real (TEST_POSTGRES_URL), Telegram and Redis are faked, the scheduler is replaced
with a dictionary.
"""
import asyncio
import functools
import itertools
import os
from datetime import datetime, timedelta, timezone

import pytest
from aiogram import Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import AnswerCallbackQuery, AnswerPreCheckoutQuery, DeleteMessages, RefundStarPayment, SendDocument, SendInvoice, SendMediaGroup, SendMessage
from aiogram.types import (
    CallbackQuery,
    Chat,
    ChatMemberLeft,
    ChatMemberMember,
    ChatMemberUpdated,
    Message,
    MessageOriginChannel,
    PhotoSize,
    PreCheckoutQuery,
    SuccessfulPayment,
    Update,
    User,
    Video,
)

from app.config import config
from app.db import ads as ads_db
from app.db import filters as filters_db
from app.db import groups as groups_db
from app.db import payments as payments_db
from app.db import users as users_db
from app.db.create_tables import create_tables
from app.db.pool import db
from app.handlers import ad_filter, connect_routers, logs
from app.keyboards.callbacks import (
    AdminCb, CategoryCb, ChannelCb, DaysCb, FilterCb, GroupCb, MenuCb, MyAdCb, OwnerCatCb, SelCb, StepCb, TagCb, TimeCb, WaitCb,
)
from app.redis import functions as redis_functions
from app.scheduler import ad_publish
from app.services import auto_delivery, channel, payments, posts, publishing, roles
from tests.fakes import BOT_USER, FakeRedis, make_bot

TEST_URL = os.getenv("TEST_POSTGRES_URL")
pytestmark = pytest.mark.skipif(not TEST_URL, reason="TEST_POSTGRES_URL is not set")

OWNER = config.OWNER
SELLER = 10
CLIENT = 20
GROUP_ID = -1009000

_update_ids = itertools.count(1)


class Telegram:
    """Sends updates to the dispatcher on behalf of users."""

    def __init__(self, dp, bot, session):
        self.dp, self.bot, self.session = dp, bot, session

    async def _feed(self, **update):
        # Raw JSON, as Telegram sends it: aiogram then binds every object to the bot
        raw = Update(update_id=next(_update_ids), **update).model_dump(mode="json", exclude_none=True)
        await self.dp.feed_raw_update(self.bot, raw)

    @staticmethod
    def _user(user_id):
        return User(id=user_id, is_bot=False, first_name=f"User{user_id}", username=f"user{user_id}")

    def _message(self, user_id, **fields):
        return Message(
            message_id=next(_update_ids),
            date=datetime.now(timezone.utc),
            chat=Chat(id=user_id, type="private"),
            from_user=self._user(user_id),
            **fields,
        )

    async def text(self, user_id, text):
        await self._feed(message=self._message(user_id, text=text))

    async def photo(self, user_id, file_id, album=None, caption=None):
        photo = [PhotoSize(file_id=file_id, file_unique_id=file_id, width=10, height=10)]
        await self._feed(message=self._message(user_id, photo=photo, media_group_id=album, caption=caption))

    async def group_text(self, user_id, group_id, title, text):
        await self._feed(message=Message(
            message_id=next(_update_ids),
            date=datetime.now(timezone.utc),
            chat=Chat(id=group_id, type="supergroup", title=title),
            from_user=self._user(user_id),
            text=text,
        ))

    async def video(self, user_id, file_id):
        video = Video(file_id=file_id, file_unique_id=file_id, width=10, height=10, duration=1)
        await self._feed(message=self._message(user_id, video=video))

    async def press(self, user_id, callback_data):
        menu = Message(
            message_id=next(_update_ids),
            date=datetime.now(timezone.utc),
            chat=Chat(id=user_id, type="private"),
            from_user=BOT_USER,
            text="menu",
        )
        data = callback_data if isinstance(callback_data, str) else callback_data.pack()
        await self._feed(callback_query=CallbackQuery(
            id=str(next(_update_ids)), from_user=self._user(user_id), chat_instance="x", data=data, message=menu,
        ))

    async def add_bot_to_group(self, user_id, group_id, title, anonymous=False):
        adder = User(id=1087968824, is_bot=True, first_name="Group") if anonymous else self._user(user_id)
        await self._feed(my_chat_member=ChatMemberUpdated(
            chat=Chat(id=group_id, type="supergroup", title=title),
            from_user=adder,
            date=datetime.now(timezone.utc),
            old_chat_member=ChatMemberLeft(user=BOT_USER),
            new_chat_member=ChatMemberMember(user=BOT_USER),
        ))

    async def remove_bot_from_group(self, group_id, title):
        self.session.bot_gone.add(group_id)
        await self._feed(my_chat_member=ChatMemberUpdated(
            chat=Chat(id=group_id, type="supergroup", title=title),
            from_user=self._user(1),
            date=datetime.now(timezone.utc),
            old_chat_member=ChatMemberMember(user=BOT_USER),
            new_chat_member=ChatMemberLeft(user=BOT_USER),
        ))

    def texts_to(self, chat_id) -> list[str]:
        return [r.text for r in self.session.requests if getattr(r, "chat_id", None) == chat_id and getattr(r, "text", None)]

    def last_text_to(self, chat_id) -> str:
        return self.texts_to(chat_id)[-1]


@functools.cache
def _dispatcher() -> Dispatcher:
    dp = Dispatcher(storage=MemoryStorage())
    asyncio.run(connect_routers.connect_routers(dp))
    return dp


def test_routers_are_connected():
    assert len(_dispatcher().sub_routers) == 11


@pytest.fixture
def tg(monkeypatch):
    bot, session = make_bot()
    monkeypatch.setattr(redis_functions, "redis_client", FakeRedis())
    monkeypatch.setattr(ad_publish, "bot", bot)

    # Scheduler -> plain dictionaries
    jobs = {}
    monkeypatch.setattr(publishing, "schedule_publish", lambda ad_id, run_at: jobs.__setitem__(("publish", ad_id), run_at))
    monkeypatch.setattr(ad_publish, "schedule_publish", lambda ad_id, run_at: jobs.__setitem__(("publish", ad_id), run_at))
    monkeypatch.setattr(ad_publish, "schedule_expire", lambda ad_id, run_at: jobs.__setitem__(("expire", ad_id), run_at))
    monkeypatch.setattr("app.handlers.my_posts.cancel_jobs", lambda ad_id: [jobs.pop((k, ad_id), None) for k in ("publish", "expire")])
    monkeypatch.setattr("app.handlers.my_posts.schedule_publish", lambda ad_id, run_at: jobs.__setitem__(("publish", ad_id), run_at))
    monkeypatch.setattr(auto_delivery, "GROUP_SEND_DELAY", 0)
    monkeypatch.setattr(ad_filter, "send_ads_to_group", functools.partial(posts.send_ads_to_group, delay=0))

    telegram = Telegram(_dispatcher(), bot, session)
    telegram.jobs = jobs
    return telegram


def run(scenario):
    async def wrapper():
        db._dsn = TEST_URL
        await db.connect()
        try:
            pool = await db.get_pool()
            await pool.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
            await create_tables()
            await scenario()
            await asyncio.gather(*ad_filter._tasks, *auto_delivery.tasks)
        finally:
            await db.disconnect()

    asyncio.run(wrapper())


def test_full_flow(tg, monkeypatch):
    # Limits for regular users are checked in test_user_limits
    monkeypatch.setattr(config, "MAX_GROUPS", 5)
    monkeypatch.setattr(config, "MAX_WAITING_POSTS", 5)

    async def scenario():
        # --- The owner creates a category ---
        await tg.text(OWNER, "/start")
        await tg.press(OWNER, MenuCb(action="categories"))
        await tg.press(OWNER, OwnerCatCb(action="add"))
        await tg.text(OWNER, "Авто")
        assert "Категория «Авто» добавлена" in tg.last_text_to(OWNER)
        await tg.text(OWNER, "/menu")
        await tg.press(OWNER, MenuCb(action="categories"))
        await tg.press(OWNER, OwnerCatCb(action="add"))
        await tg.text(OWNER, "авто")
        assert "уже есть" in tg.last_text_to(OWNER)

        pool = await db.get_pool()
        auto = await pool.fetchval("SELECT id FROM categories WHERE name = 'Авто'")

        # --- A seller sends photos with the text in the caption: published right away ---
        await tg.text(SELLER, "/start")
        await tg.press(SELLER, MenuCb(action="create"))
        await tg.press(SELLER, CategoryCb(flow="ad", category_id=auto))
        await tg.photo(SELLER, "photo-1", album="album-1", caption="Toyota Camry 2018, один владелец, Алматы.")
        await tg.photo(SELLER, "photo-2", album="album-1")
        await tg.video(SELLER, "video-1")
        acks = [t for t in tg.texts_to(SELLER) if t.startswith("📎 Добавлено")]
        assert len(acks) == 2  # one answer per album

        await tg.press(SELLER, StepCb(step="content_done"))  # the caption is the text: straight to the price
        await tg.text(SELLER, "дорого")
        assert "Не понял цену" in tg.last_text_to(SELLER)
        await tg.text(SELLER, "1 500 000")
        await tg.text(SELLER, "+7 700 123 45 67")

        await tg.press(SELLER, StepCb(step="ad_tags_done"))  # no tags yet -> alert, still on this step
        await tg.press(SELLER, StepCb(step="tags_new"))
        await tg.text(SELLER, "#красное легковое_авто")
        await tg.press(SELLER, StepCb(step="ad_tags_done"))
        await tg.press(SELLER, StepCb(step="publish_now"))
        await tg.text(SELLER, "31")
        assert "от 1 до 30" in tg.last_text_to(SELLER)
        await tg.text(SELLER, "10 дней")

        preview = tg.session.sent(SendMediaGroup, SELLER)
        assert len(preview) == 1 and len(preview[0].media) == 3
        caption = preview[0].media[0].caption
        assert "Toyota Camry" in caption and "#красное #легковое_авто" in caption and "+7 700 123 45 67" in caption
        assert "Всё верно?" in tg.last_text_to(SELLER)

        await tg.press(SELLER, StepCb(step="confirm"))
        published = tg.session.sent(SendMediaGroup, config.CHANNEL)
        assert len(published) == 1 and [m.media for m in published[0].media] == ["photo-1", "photo-2", "video-1"]

        first = (await ads_db.get_user_ads(SELLER))[0]
        assert first["status"] == "active" and first["price"] == 1_500_000 and first["contact"] == "+7 700 123 45 67"
        assert (tg.jobs[("expire", first["id"])] - datetime.now(timezone.utc)).days in (9, 10)

        # --- Two more posts: text only, scheduled with the time picker. There is no limit on waiting posts ---
        red = await pool.fetchval("SELECT id FROM tags WHERE name = 'красное'")
        for text in ("Велосипед почти новый, без фото.", "Самокат детский, почти новый."):
            await tg.press(SELLER, MenuCb(action="create"))
            await tg.press(SELLER, CategoryCb(flow="ad", category_id=auto))
            await tg.text(SELLER, text)
            await tg.text(SELLER, "30000")
            await tg.press(SELLER, StepCb(step="contact_skip"))
            await tg.press(SELLER, TagCb(flow="ad", tag_id=red, page=0))
            await tg.press(SELLER, StepCb(step="ad_tags_done"))
            await tg.press(SELLER, StepCb(step="publish_pick"))
            await tg.press(SELLER, TimeCb(minutes=-1440))  # can't go into the past
            await tg.press(SELLER, TimeCb(minutes=60))
            await tg.press(SELLER, StepCb(step="time_done"))
            await tg.press(SELLER, DaysCb(days=3))
            await tg.press(SELLER, StepCb(step="confirm"))

        waiting = await ads_db.get_scheduled_ads(SELLER)
        assert len(waiting) == 2 and all(("publish", ad["id"]) in tg.jobs for ad in waiting)
        delay = waiting[0]["publish_at"] - datetime.now(timezone.utc)
        assert timedelta(minutes=55) < delay < timedelta(minutes=63)
        assert len(tg.session.sent(SendMediaGroup, config.CHANNEL)) == 1  # not published yet

        # The waiting list: a card per post
        await tg.press(SELLER, MenuCb(action="waiting"))
        assert "Ожидают публикации: 2" in tg.last_text_to(SELLER)

        # Change the time of the first one, publish the second one now
        await tg.press(SELLER, WaitCb(action="time", ad_id=waiting[0]["id"]))
        await tg.press(SELLER, TimeCb(minutes=1440))
        await tg.press(SELLER, StepCb(step="resched_done"))
        moved = await ads_db.get_ad(waiting[0]["id"])
        assert moved["publish_at"] - waiting[0]["publish_at"] > timedelta(hours=23)
        assert tg.jobs[("publish", moved["id"])] == moved["publish_at"]

        await tg.press(CLIENT, WaitCb(action="now", ad_id=waiting[1]["id"]))  # not their post
        assert (await ads_db.get_ad(waiting[1]["id"]))["status"] == "scheduled"
        await tg.press(SELLER, WaitCb(action="now", ad_id=waiting[1]["id"]))
        assert (await ads_db.get_ad(waiting[1]["id"]))["status"] == "active"
        assert ("publish", waiting[1]["id"]) not in tg.jobs

        # --- A client adds groups ---
        await tg.text(CLIENT, "/start")
        await tg.press(CLIENT, MenuCb(action="select"))
        assert "Сначала добавьте группу" in tg.last_text_to(CLIENT)

        # Added by an anonymous admin: not linked, the group gets instructions; "Обновить" links it
        await tg.add_bot_to_group(CLIENT, GROUP_ID, "Моя лента", anonymous=True)
        assert await groups_db.get_group(GROUP_ID) is None
        assert "администратор группы должен нажать кнопку" in tg.last_text_to(GROUP_ID)
        tg.session.not_admins.add(SELLER)
        await tg.press(SELLER, GroupCb(action="refresh"))  # a regular member can't take it
        assert await groups_db.get_group(GROUP_ID) is None
        tg.session.not_admins.clear()
        await tg.press(CLIENT, GroupCb(action="refresh"))
        assert (await groups_db.get_group(GROUP_ID))["owner_telegram_id"] == CLIENT
        assert "Добавлены: «Моя лента»" in tg.last_text_to(CLIENT)

        # A command for another bot is not ours
        await tg.group_text(CLIENT, -1009005, "Старая лента", "/addgroup@OtherBot")
        assert await groups_db.get_group(-1009005) is None

        # A group the bot was in before the bot remembered groups: /addgroup in the group itself
        await tg.group_text(CLIENT, -1009005, "Старая лента", "/addgroup@adfinder_test_bot")
        assert (await groups_db.get_group(-1009005))["owner_telegram_id"] == CLIENT
        assert "Группа добавлена" in tg.last_text_to(-1009005)
        await tg.press(CLIENT, GroupCb(action="unlink_ok", group_id=-1009005))

        # An anonymous admin writes /addgroup: the bot answers with a button, the admin confirms in the bot
        tg.session.not_admins.add(1087968824)  # Telegram's "Group" account, not a real admin
        await tg.group_text(1087968824, -1009006, "Анонимная", "/addgroup")
        assert "нажать кнопку" in tg.last_text_to(-1009006)
        tg.session.not_admins.add(SELLER)
        await tg.text(SELLER, "/start g-1009006")  # not an admin there
        assert "может только её администратор" in tg.last_text_to(SELLER)
        tg.session.not_admins.clear()
        await tg.text(CLIENT, "/start g-1009006")
        assert (await groups_db.get_group(-1009006))["owner_telegram_id"] == CLIENT
        assert "подключена" in tg.last_text_to(CLIENT)
        await tg.press(CLIENT, GroupCb(action="unlink_ok", group_id=-1009006))

        # Adding the bot as a regular admin links the group too: a user can have many groups
        await tg.add_bot_to_group(CLIENT, -1009001, "Вторая лента")
        await tg.add_bot_to_group(CLIENT, -1009002, "Третья лента")
        assert len(await groups_db.get_user_groups(CLIENT)) == 3
        assert any("«Вторая лента» добавлена" in t for t in tg.texts_to(CLIENT))

        # A regular member adding the bot again can't take the group
        tg.session.not_admins.add(SELLER)
        await tg.add_bot_to_group(SELLER, GROUP_ID, "Моя лента")
        assert (await groups_db.get_group(GROUP_ID))["owner_telegram_id"] == CLIENT
        tg.session.not_admins.clear()

        # The bot is removed from the third group: it is dropped and the client is told
        await tg.remove_bot_from_group(-1009002, "Третья лента")
        assert await groups_db.get_group(-1009002) is None
        assert "Бота удалили из группы «Третья лента»" in tg.last_text_to(CLIENT)

        # The second group is switched off
        await tg.press(CLIENT, GroupCb(action="toggle", group_id=-1009001))
        assert not (await groups_db.get_group(-1009001))["is_enabled"]

        # --- Selection: without a filter there is nothing to send ---
        await tg.press(CLIENT, MenuCb(action="select"))
        await tg.press(CLIENT, SelCb(action="next"))
        await tg.press(CLIENT, SelCb(action="by_filters"))
        assert "Отправлять нечего" in tg.last_text_to(CLIENT) and "не задан фильтр" in tg.last_text_to(CLIENT)

        # The common filter
        await tg.press(CLIENT, FilterCb(action="edit", group_id=0))
        await tg.press(CLIENT, CategoryCb(flow="flt", category_id=auto))
        await tg.press(CLIENT, TagCb(flow="flt", tag_id=red, page=0))
        await tg.press(CLIENT, StepCb(step="flt_tags_done"))
        await tg.text(CLIENT, "до 2 000 000")
        assert "Фильтр сохранён" in tg.last_text_to(CLIENT)

        # Only the enabled group is chosen at first
        await tg.press(CLIENT, MenuCb(action="select"))
        await tg.press(CLIENT, SelCb(action="next"))
        await tg.press(CLIENT, SelCb(action="by_filters"))
        await asyncio.gather(*ad_filter._tasks)

        delivered = tg.session.sent(SendMediaGroup, GROUP_ID)
        assert len(delivered) == 1 and "Toyota Camry" in delivered[0].media[0].caption
        assert any("Самокат" in t for t in tg.texts_to(GROUP_ID))  # a text-only post
        assert not tg.session.sent(SendMediaGroup, -1009001)
        assert "Подборка доставлена" in tg.last_text_to(CLIENT) and "«Моя лента»: 2 объявл." in tg.last_text_to(CLIENT)

        # The pause is on now; admins have none
        await tg.press(CLIENT, MenuCb(action="select"))
        assert "Следующую подборку можно сделать" in tg.last_text_to(CLIENT)

        # --- The seller deletes the waiting post (a second press confirms) and stops the published one ---
        await tg.press(SELLER, WaitCb(action="del", ad_id=moved["id"]))
        assert (await ads_db.get_ad(moved["id"])) is not None
        await tg.press(SELLER, WaitCb(action="del_ok", ad_id=moved["id"]))
        assert await ads_db.get_ad(moved["id"]) is None
        assert ("publish", moved["id"]) not in tg.jobs

        await tg.press(SELLER, MyAdCb(action="stop", ad_id=first["id"]))
        assert (await ads_db.get_ad(first["id"]))["status"] == "active"  # the first press only asks
        await tg.press(SELLER, MyAdCb(action="stop_ok", ad_id=first["id"]))
        assert (await ads_db.get_ad(first["id"]))["status"] == "expired"
        deleted = tg.session.sent(DeleteMessages, config.CHANNEL)
        assert len(deleted) == 1 and len(deleted[0].message_ids) == 3
        # Old previews and post cards in the private chat are cleaned up too
        assert tg.session.sent(DeleteMessages, SELLER)

        # --- Unlinking a group ---
        await tg.press(CLIENT, GroupCb(action="unlink_ok", group_id=GROUP_ID))
        assert await groups_db.get_group(GROUP_ID) is None

        # Nothing went to the fallback "unknown message" handler by mistake
        for chat in (OWNER, SELLER, CLIENT):
            assert not any("Не понял сообщение" in t for t in tg.texts_to(chat)), chat

    run(scenario)


async def _prepare() -> tuple[int, int]:
    """A category with the tag "красное"."""
    await users_db.upsert_user(SELLER, "s", "S")
    await users_db.upsert_user(CLIENT, "c", "C")
    pool = await db.get_pool()
    category = await pool.fetchval("INSERT INTO categories (name) VALUES ('Авто') RETURNING id")
    tag = await pool.fetchval("INSERT INTO tags (category_id, name) VALUES ($1, 'красное') RETURNING id", category)
    return category, tag


async def _new_post(tg, category, tag, price="500", when="publish_now", days=7):
    await tg.press(SELLER, MenuCb(action="create"))
    await tg.press(SELLER, CategoryCb(flow="ad", category_id=category))
    await tg.photo(SELLER, "photo", caption="Продаю машину в хорошем состоянии")
    await tg.photo(SELLER, "photo-2")
    await tg.press(SELLER, StepCb(step="content_done"))
    await tg.text(SELLER, price)
    await tg.press(SELLER, StepCb(step="contact_skip"))
    await tg.press(SELLER, TagCb(flow="ad", tag_id=tag, page=0))
    await tg.press(SELLER, StepCb(step="ad_tags_done"))
    if when == "later":
        await tg.press(SELLER, StepCb(step="publish_pick"))
        await tg.press(SELLER, TimeCb(minutes=60))
        await tg.press(SELLER, StepCb(step="time_done"))
    else:
        await tg.press(SELLER, StepCb(step="publish_now"))
    await tg.press(SELLER, DaysCb(days=days))
    await tg.press(SELLER, StepCb(step="confirm"))
    await asyncio.gather(*auto_delivery.tasks)


def test_auto_selection_and_group_filters(tg, monkeypatch):
    monkeypatch.setattr(config, "MAX_GROUPS", 2)

    async def scenario():
        category, tag = await _prepare()
        pool = await db.get_pool()
        other = await pool.fetchval("INSERT INTO categories (name) VALUES ('Дом') RETURNING id")
        await _new_post(tg, category, tag)  # published before automatic selection was on

        await tg.add_bot_to_group(CLIENT, GROUP_ID, "Лента")
        await tg.add_bot_to_group(CLIENT, -1009001, "Дома")
        await filters_db.save_filter(CLIENT, None, category, [tag], None, 1000)  # common
        await filters_db.save_filter(CLIENT, -1009001, other, [], None, None)  # own: another category

        await tg.press(CLIENT, GroupCb(action="auto"))
        assert await users_db.is_auto(CLIENT)
        assert not tg.session.sent(SendMediaGroup, GROUP_ID)

        await _new_post(tg, category, tag, price="5000")  # too expensive
        assert not tg.session.sent(SendMediaGroup, GROUP_ID)
        await _new_post(tg, category, tag, price="900")
        assert len(tg.session.sent(SendMediaGroup, GROUP_ID)) == 1
        assert not tg.session.sent(SendMediaGroup, -1009001)  # its own filter wins there

        # Back to the common filter: the next post goes to both
        await tg.press(CLIENT, FilterCb(action="reset", group_id=-1009001))
        await _new_post(tg, category, tag, price="900")
        assert len(tg.session.sent(SendMediaGroup, GROUP_ID)) == 2
        assert len(tg.session.sent(SendMediaGroup, -1009001)) == 1

        # A disabled group gets nothing
        await tg.press(CLIENT, GroupCb(action="toggle", group_id=-1009001))
        await _new_post(tg, category, tag, price="900")
        assert len(tg.session.sent(SendMediaGroup, -1009001)) == 1

        # A restart sends nothing twice, but finishes a delivery that was cut off
        await auto_delivery.restore_deliveries(tg.bot)
        await asyncio.gather(*auto_delivery.tasks)
        assert len(tg.session.sent(SendMediaGroup, GROUP_ID)) == 3
        await pool.execute("DELETE FROM group_sent_ads WHERE group_id = $1", GROUP_ID)
        await auto_delivery.restore_deliveries(tg.bot)
        await asyncio.gather(*auto_delivery.tasks)
        assert len(tg.session.sent(SendMediaGroup, GROUP_ID)) == 6

        # Someone else can't touch the client's groups; turning automatic selection off stops it
        await tg.press(SELLER, GroupCb(action="toggle", group_id=GROUP_ID))
        assert (await groups_db.get_group(GROUP_ID))["is_enabled"]
        await tg.press(CLIENT, GroupCb(action="auto"))
        await _new_post(tg, category, tag, price="900")
        assert len(tg.session.sent(SendMediaGroup, GROUP_ID)) == 6

    run(scenario)


def test_auto_delivery_failure(tg, monkeypatch):
    async def no_rights(bot, chat_id, ad):
        raise TelegramBadRequest(method=SendMessage(chat_id=chat_id, text="x"), message="not enough rights")

    async def scenario():
        category, tag = await _prepare()
        await tg.add_bot_to_group(CLIENT, GROUP_ID, "Лента")
        await filters_db.save_filter(CLIENT, None, category, [], None, None)
        await users_db.set_auto(CLIENT, True)
        monkeypatch.setattr(auto_delivery, "send_ad", no_rights)
        await _new_post(tg, category, tag)
        await _new_post(tg, category, tag)

        assert len([t for t in tg.texts_to(CLIENT) if "Не получилось отправить" in t]) == 1  # one warning a day
        pool = await db.get_pool()
        assert await pool.fetchval("SELECT count(*) FROM group_sent_ads") == 0  # can be sent later

    run(scenario)


def test_stars_payment(tg, monkeypatch):
    monkeypatch.setattr(config, "POST_PRICE_STARS", 5)
    monkeypatch.setattr(config, "MAX_WAITING_POSTS", 2)

    async def ask(user_id, payload, amount):
        await tg._feed(pre_checkout_query=PreCheckoutQuery(
            id="1", from_user=tg._user(user_id), currency="XTR", total_amount=amount, invoice_payload=payload,
        ))
        return tg.session.sent(AnswerPreCheckoutQuery)[-1].ok

    async def pay(payload, charge, amount):
        await tg._feed(message=tg._message(SELLER, successful_payment=SuccessfulPayment(
            currency="XTR", total_amount=amount, invoice_payload=payload,
            telegram_payment_charge_id=charge, provider_payment_charge_id="",
        )))

    def refunds():
        return [r.telegram_payment_charge_id for r in tg.session.sent(RefundStarPayment)]

    async def scenario():
        category, tag = await _prepare()
        await _new_post(tg, category, tag, when="later", days=3)
        first = tg.session.sent(SendInvoice, SELLER)[-1]
        assert first.currency == "XTR" and first.prices[0].amount == 15
        assert not await ads_db.get_scheduled_ads(SELLER)  # nothing is created before the payment
        await _new_post(tg, category, tag, when="later", days=3)
        second = tg.session.sent(SendInvoice, SELLER)[-1]

        assert await ask(SELLER, first.payload, 15)
        assert not await ask(SELLER, first.payload, 1)
        assert not await ask(CLIENT, first.payload, 15)
        assert not await ask(SELLER, "post:999", 15)

        # The payment arrives in the middle of another dialog, and twice
        await tg.press(SELLER, MenuCb(action="create"))
        await pay(first.payload, "charge-1", 15)
        await pay(first.payload, "charge-1", 15)
        ad = (await ads_db.get_scheduled_ads(SELLER))[0]
        assert ad["active_days"] == 3 and not refunds()

        # Several posts can wait: the second one is paid too
        assert await ask(SELLER, second.payload, 15)
        await pay(second.payload, "charge-2", 15)
        assert len(await ads_db.get_scheduled_ads(SELLER)) == 2 and not refunds()

        # Over the limit: refused before the payment, and refunded if it was paid anyway
        await _new_post(tg, category, tag, when="later", days=3)
        third = tg.session.sent(SendInvoice, SELLER)[-1]
        assert not await ask(SELLER, third.payload, 15)
        await pay(third.payload, "charge-x", 15)
        assert refunds() == ["charge-x"] and len(await ads_db.get_scheduled_ads(SELLER)) == 2

        # Deleting a post before publication returns the Stars, once
        await tg.press(SELLER, WaitCb(action="del_ok", ad_id=ad["id"]))
        await tg.press(SELLER, WaitCb(action="del_ok", ad_id=ad["id"]))
        assert refunds() == ["charge-x", "charge-1"]

        # The bot stopped right after the payment: the post is published on the next start
        await _new_post(tg, category, tag)
        payment_id = int(tg.session.sent(SendInvoice, SELLER)[-1].payload.removeprefix("post:"))
        await payments_db.mark_paid(payment_id, SELLER, "charge-3")
        await payments.restore_payments(tg.bot)
        await payments.restore_payments(tg.bot)
        assert len(tg.session.sent(SendMediaGroup, config.CHANNEL)) == 1
        assert (await payments_db.get_payment(payment_id))["status"] == "done"

        await tg.text(SELLER, "/paysupport")
        assert "Вопросы по оплате" in tg.last_text_to(SELLER)

    run(scenario)


def test_admins(tg, monkeypatch, tmp_path):
    monkeypatch.setattr(config, "POST_PRICE_STARS", 5)
    monkeypatch.setattr(logs, "LOGS_DIR", tmp_path)

    async def scenario():
        await _prepare()
        assert await payments.post_cost(SELLER, 7) == 35 and await payments.post_cost(OWNER, 7) == 0

        # Only the owner manages admins
        await tg.press(CLIENT, AdminCb(action="add"))
        await tg.text(CLIENT, str(SELLER))
        assert not await users_db.get_admins()

        await tg.press(OWNER, MenuCb(action="admins"))
        await tg.press(OWNER, AdminCb(action="add"))
        await tg.text(OWNER, "не число")
        assert "цифрами" in tg.last_text_to(OWNER)
        await tg.text(OWNER, str(CLIENT))
        assert "теперь админ" in tg.last_text_to(OWNER)
        assert [a["telegram_id"] for a in await users_db.get_admins()] == [CLIENT]

        # An admin posts for free, gets logs and categories, but can't manage admins
        assert await payments.post_cost(CLIENT, 7) == 0
        (tmp_path / "app.log").write_text("hello", encoding="utf-8")
        await tg.text(CLIENT, "/logs")
        await tg.text(SELLER, "/logs")  # not allowed
        assert [d.chat_id for d in tg.session.sent(SendDocument)] == [CLIENT]
        await tg.press(CLIENT, MenuCb(action="categories"))
        assert "Категории" in tg.last_text_to(CLIENT)
        await tg.press(CLIENT, AdminCb(action="del", user_id=CLIENT))
        assert await users_db.get_admins()

        # ADMINS from .env can't be removed in the bot
        monkeypatch.setattr(config, "ADMINS", {SELLER})
        await roles.seed_admins()
        await tg.press(OWNER, AdminCb(action="del", user_id=SELLER))
        await tg.press(OWNER, AdminCb(action="del", user_id=CLIENT))
        assert [a["telegram_id"] for a in await users_db.get_admins()] == [SELLER]

    run(scenario)


def test_logs_command(tg, monkeypatch, tmp_path):
    monkeypatch.setattr(logs, "LOGS_DIR", tmp_path)

    async def scenario():
        await tg.text(OWNER, "/logs")
        assert "логов нет" in tg.last_text_to(OWNER)
        (tmp_path / "app.log").write_text("hello", encoding="utf-8")
        await tg.text(OWNER, "/logs 99")
        assert "/logs 3" in tg.last_text_to(OWNER)

        await tg.text(OWNER, "/logs")
        await tg.text(SELLER, "/logs")  # not allowed
        assert [d.chat_id for d in tg.session.sent(SendDocument)] == [OWNER]

        # Even errors alone are too big for Telegram
        monkeypatch.setattr(logs, "MAX_FILE_SIZE", 1)
        (tmp_path / "error.log").write_text("boom", encoding="utf-8")
        await tg.text(OWNER, "/logs")
        assert "больше 50 МБ" in tg.last_text_to(OWNER)
        assert len(tg.session.sent(SendDocument)) == 1

    run(scenario)


def test_user_limits(tg, monkeypatch):
    """A regular user: one waiting post (and one group, if MAX_GROUPS=1). Admins: no limits."""
    monkeypatch.setattr(config, "MAX_GROUPS", 1)

    async def scenario():
        category, tag = await _prepare()

        await _new_post(tg, category, tag, when="later")
        await _new_post(tg, category, tag, when="later")  # refused
        assert len(await ads_db.get_scheduled_ads(SELLER)) == 1
        assert any("ждёт публикации" in (a.text or "") for a in tg.session.sent(AnswerCallbackQuery))
        await _new_post(tg, category, tag)  # "publish now" is not limited
        assert len(await ads_db.get_user_ads(SELLER)) == 1

        await users_db.add_admin(SELLER, OWNER)
        for _ in range(7):
            await _new_post(tg, category, tag, when="later")
        assert await ads_db.count_scheduled_ads(SELLER) == 8

        # A new group replaces the old one for a regular user
        await tg.add_bot_to_group(CLIENT, GROUP_ID, "Первая")
        await tg.add_bot_to_group(CLIENT, -1009001, "Вторая")
        assert [g["group_id"] for g in await groups_db.get_user_groups(CLIENT)] == [-1009001]
        assert "Прежняя группа «Первая» отвязана" in tg.last_text_to(CLIENT)
        await tg.press(CLIENT, GroupCb(action="refresh"))  # doesn't take "Первая" back
        assert len(await groups_db.get_user_groups(CLIENT)) == 1

        # An admin keeps all of them
        await tg.add_bot_to_group(SELLER, -1009002, "А")
        await tg.add_bot_to_group(SELLER, -1009003, "Б")
        assert len(await groups_db.get_user_groups(SELLER)) == 2

    run(scenario)


def test_owner_changes_channel(tg, monkeypatch):
    old, new, private = config.CHANNEL, -1002000000001, -1002000000002
    monkeypatch.setattr(config, "CHANNEL", old)  # restored after the test
    tg.session.channels = {
        old: {},
        new: {"username": "new_channel"},
        private: {"can_post": False},
        -1002000000003: {"username": "some_group", "type": "supergroup"},
    }

    async def scenario():
        category, tag = await _prepare()
        await _new_post(tg, category, tag)
        first = (await ads_db.get_user_ads(SELLER))[0]
        assert first["channel_id"] == old
        await _new_post(tg, category, tag, when="later")
        waiting = (await ads_db.get_scheduled_ads(SELLER))[0]

        # Only the owner can do it, an admin can't
        await users_db.add_admin(CLIENT, OWNER)
        await tg.press(CLIENT, MenuCb(action="channel"))
        await tg.press(CLIENT, ChannelCb(action="change"))
        await tg.text(CLIENT, "@new_channel")
        assert config.CHANNEL == old

        await tg.press(OWNER, MenuCb(action="channel"))
        assert "Канал &lt;" in tg.last_text_to(OWNER)
        await tg.press(OWNER, ChannelCb(action="change"))
        for wrong, answer in (
            ("что-то", "Не понял адрес"),
            ("https://t.me/+AbCdEf123", "Не понял адрес"),
            ("@unknown_channel", "Не вижу такой канал"),
            ("@some_group", "Это не канал"),
            (str(private), "не может публиковать"),
        ):
            await tg.text(OWNER, wrong)
            assert answer in tg.last_text_to(OWNER), wrong
            assert config.CHANNEL == old

        await tg.text(OWNER, "https://t.me/new_channel/15")
        assert "✅" in tg.last_text_to(OWNER) and config.CHANNEL == new

        # The waiting post goes to the new channel, the old one is deleted from the old channel
        await ad_publish.publish_ad(waiting["id"])
        assert (await ads_db.get_ad(waiting["id"]))["channel_id"] == new
        for ad_id in (first["id"], waiting["id"]):
            await tg.press(SELLER, MyAdCb(action="stop_ok", ad_id=ad_id))
        assert [d.chat_id for d in tg.session.sent(DeleteMessages) if d.chat_id != SELLER] == [old, new]

        # The choice survives a restart
        config.CHANNEL = old
        await channel.load_channel()
        assert config.CHANNEL == new

        # A private channel: by a forwarded post
        tg.session.channels[private]["can_post"] = True
        await tg.press(OWNER, ChannelCb(action="change"))
        origin = MessageOriginChannel(
            date=datetime.now(timezone.utc), chat=Chat(id=private, type="channel", title="P"), message_id=3,
        )
        await tg._feed(message=tg._message(OWNER, text="пост", forward_origin=origin))
        assert config.CHANNEL == private

    run(scenario)
