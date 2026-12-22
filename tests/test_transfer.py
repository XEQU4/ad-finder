"""The owner hands the bot over: the new one gets a clean bot, and the tech support is a visible, removable admin."""
import io
import zipfile
from datetime import datetime, timedelta

import pytest
from aiogram.exceptions import TelegramForbiddenError
from aiogram.methods import DeleteMessages, LeaveChat, RefundStarPayment, SendChatAction, SendMediaGroup

from app.config import config
from app.db import ads as ads_db
from app.db import categories as categories_db
from app.db import payments as payments_db
from app.db import settings as settings_db
from app.db import users as users_db
from app.db.pool import db
from app.keyboards.callbacks import AdminCb, ChannelCb, MenuCb
from app.redis import functions as redis_functions
from app.scheduler import ad_publish
from app.services import channel, ownership, payments, support
from app.services.log_archive import build_log_archive
from test_flow import CLIENT, GROUP_ID, OWNER, SELLER, _new_post, _prepare, pytestmark as needs_db, run, tg  # noqa: F401

BUYER, STRANGER, SUPPORT = 50, 60, 70
NEW_CHANNEL = -1002000000009


@pytest.fixture
def restore_config():
    saved = dict(vars(config))
    yield
    vars(config).update(saved)


@needs_db
def test_transfer(tg, restore_config, monkeypatch):  # noqa: F811
    monkeypatch.setattr(ownership, "cancel_jobs", lambda ad_id: [tg.jobs.pop((k, ad_id), None) for k in ("publish", "expire")])
    config.SUPPORT = SUPPORT
    config.ADMINS = {CLIENT}
    old_channel = config.CHANNEL
    make_request = tg.session.make_request

    async def unreachable(bot, method, timeout=None):
        if isinstance(method, SendChatAction) and method.chat_id == STRANGER:
            raise TelegramForbiddenError(method=method, message="Forbidden: bot was blocked by the user")
        return await make_request(bot, method, timeout)

    monkeypatch.setattr(tg.session, "make_request", unreachable)
    # Private chats for get_chat
    tg.session.channels = {
        BUYER: {"type": "private", "username": "buyer"},
        SUPPORT: {"type": "private", "username": "helper"},
        NEW_CHANNEL: {"username": "new_channel"},
    }

    async def scenario():
        category, tag = await _prepare()
        pool = await db.get_pool()
        await support.seed_support()
        await users_db.add_admin(CLIENT, OWNER)
        await tg.add_bot_to_group(CLIENT, GROUP_ID, "Лента")
        await _new_post(tg, category, tag)
        await _new_post(tg, category, tag, when="later")
        active = (await ads_db.get_user_ads(SELLER))[0]["id"]
        waiting = (await ads_db.get_scheduled_ads(SELLER))[0]["id"]

        # Paid: an active post, a waiting one, one being created; an unpaid invoice; an old refund
        draft = {"category_id": category}
        for number, (status, ad_id) in enumerate(
            (("done", active), ("done", waiting), ("paid", None), ("pending", None), ("refunded", None)), 1,
        ):
            await payments_db.create_payment(SELLER, 5, draft)
            charge = None if status == "pending" else f"charge-{number}"
            await pool.execute(
                "UPDATE payments SET status = $2, ad_id = $3, charge_id = $4 WHERE id = $1", number, status, ad_id, charge,
            )
        await redis_functions.start_cooldown(CLIENT, "2030-01-01", 60)

        # Only the owner, and only after the dialog
        await tg.press(CLIENT, AdminCb(action="transfer"))
        await tg.press(CLIENT, AdminCb(action="transfer_ok", user_id=CLIENT))
        await tg.press(OWNER, AdminCb(action="transfer_ok", user_id=BUYER))
        assert config.OWNER == OWNER
        await tg.press(OWNER, MenuCb(action="admins"))
        assert "Техподдержка: @helper" in tg.last_text_to(OWNER)
        await tg.press(OWNER, AdminCb(action="transfer"))
        for wrong, answer in (("abc", "цифрами"), (str(OWNER), "уже владелец"), (str(STRANGER), "/start")):
            await tg.text(OWNER, wrong)
            assert answer in tg.last_text_to(OWNER), wrong
        await tg.text(OWNER, str(BUYER))
        question = tg.last_text_to(OWNER)
        assert "(@buyer)" in question and "не успели выйти (1)" in question and "Оплаченных постов в показе: 1" in question
        assert "Отменить передачу нельзя" in question and "@helper" in question

        # The database fails: nothing changes
        with monkeypatch.context() as patch:
            async def broken(*args):
                raise OSError("no database")
            patch.setattr(ownership, "transfer_in_db", broken)
            await tg.press(OWNER, AdminCb(action="transfer_ok", user_id=BUYER))
        assert "ничего не изменилось" in tg.last_text_to(OWNER)
        assert config.OWNER == OWNER and config.CHANNEL == old_channel
        assert not tg.session.sent(LeaveChat) and not tg.session.sent(RefundStarPayment)

        await tg.press(OWNER, AdminCb(action="transfer"))
        await tg.text(OWNER, str(BUYER))
        await tg.press(OWNER, AdminCb(action="transfer_ok", user_id=BUYER))
        assert "✅ Бот передан" in tg.last_text_to(OWNER)
        assert "Теперь вы владелец" in tg.last_text_to(BUYER) and "проблемам пишите: @helper" in tg.last_text_to(BUYER)

        # Stars are returned only for posts that were not published, once
        assert [r.telegram_payment_charge_id for r in tg.session.sent(RefundStarPayment)] == ["charge-2", "charge-3"]
        await payments.restore_payments(tg.bot)
        assert len(tg.session.sent(RefundStarPayment)) == 2
        assert await payments_db.get_payments_by_status("pending") == []

        assert (config.OWNER, config.ADMINS, config.CHANNEL) == (BUYER, set(), None)
        assert {r.chat_id for r in tg.session.sent(LeaveChat)} == {GROUP_ID, old_channel}
        assert [a["telegram_id"] for a in await users_db.get_admins()] == [SUPPORT]
        assert await pool.fetchval("SELECT count(*) FROM users") == 2
        for table in ("categories", "advertisements", "telegram_groups", "bot_groups"):
            assert await pool.fetchval(f"SELECT count(*) FROM {table}") == 0, table
        assert not tg.jobs and await redis_functions.cooldown_until(CLIENT) is None

        # Nothing goes to the old channel: posts can't be created until the new owner connects a channel
        await tg.text(BUYER, "/menu")
        await tg.press(SELLER, MenuCb(action="create"))
        assert "Канал для постов пока не подключён" in tg.last_text_to(SELLER)
        await tg.press(BUYER, MenuCb(action="channel"))
        assert "пока не подключён" in tg.last_text_to(BUYER)
        before = len(tg.texts_to(OWNER))
        await tg.press(OWNER, MenuCb(action="admins"))
        assert len(tg.texts_to(OWNER)) == before

        # After a restart .env still has the old owner, admins and channel
        async def restart():
            config.OWNER, config.ADMINS, config.CHANNEL, config.LOGS_SINCE = OWNER, {CLIENT}, old_channel, None
            await ownership.load_owner()
            await channel.load_channel()
            await support.seed_support()

        await restart()
        assert (config.OWNER, config.ADMINS, config.CHANNEL) == (BUYER, set(), None) and config.LOGS_SINCE

        # The new owner connects a channel and publishes; IDs of old posts are not reused
        await tg.press(BUYER, ChannelCb(action="change"))
        await tg.text(BUYER, "@new_channel")
        await restart()
        assert config.CHANNEL == NEW_CHANNEL
        await categories_db.create_category("Новое")
        new_category = await pool.fetchval("SELECT id FROM categories")
        new_tag = await pool.fetchval("INSERT INTO tags (category_id, name) VALUES ($1, 'т') RETURNING id", new_category)
        await tg.text(SELLER, "/start")
        await _new_post(tg, new_category, new_tag)
        post = (await ads_db.get_user_ads(SELLER))[0]
        assert post["id"] > waiting and post["channel_id"] == NEW_CHANNEL
        assert not await ad_publish.publish_ad(waiting)

        # The support is an ordinary admin: the owner removes it and it does not come back
        await tg.press(BUYER, AdminCb(action="del", user_id=SUPPORT))
        await restart()
        assert await users_db.get_admins() == []

        # OWNER changed in .env after the transfer: .env wins
        config.OWNER = config.ENV_OWNER = 99
        await ownership.load_owner()
        assert config.OWNER == 99
        assert await settings_db.get_setting("owner") == str(BUYER)
        assert not [d for d in tg.session.sent(DeleteMessages) if d.chat_id == old_channel]
        assert tg.session.sent(SendMediaGroup, NEW_CHANNEL)

    run(scenario)


def test_logs_before_the_transfer_are_hidden(restore_config, tmp_path):
    now = datetime.now().replace(microsecond=0)
    lines = [f"{now - timedelta(hours=h):%Y-%m-%d %H:%M:%S} | INFO | line{h}\n" for h in (3, 2, 1)]
    (tmp_path / "app.log").write_text("".join(lines), encoding="utf-8")
    config.LOGS_SINCE = now - timedelta(hours=1, minutes=30)
    content = zipfile.ZipFile(io.BytesIO(build_log_archive(7, tmp_path))).read("app.log").decode()
    assert "line1" in content and "line2" not in content and "line3" not in content
    config.LOGS_SINCE = now + timedelta(hours=1)
    assert build_log_archive(7, tmp_path) is None
