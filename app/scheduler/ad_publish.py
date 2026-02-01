import contextlib
import logging
from datetime import datetime
from typing import Optional, Iterable, Literal

from aiogram.enums import ParseMode
from aiogram.utils.media_group import MediaGroupBuilder
from apscheduler.jobstores.base import ConflictingIdError, JobLookupError

from app.db.ad_media import add_ad_media_bulk
from app.db.ads import create_ad, add_tags_to_ad, set_ad_status
from app.db.categories import get_category
from app.db.tags import create_tag, get_tags
from app.scheduler.startup import scheduler
from app.dispatcher import bot

log = logging.getLogger(__name__)

MediaType = Literal["photo", "video"]


async def ad_expire(
        ad_id: int,
        user_id: int,
        category_name: str,
        description: str,
        price: int,
        tag_names: list[str],
        media: Iterable[tuple[str, MediaType]] | None = None,
) -> None:
    caption = (
        f"{description}\n\n"
        f"КАТЕГОРИЯ: {category_name}\n"
        f"ЦЕНА: {price}\n"
        f"#{' #'.join(tag_names)}"
    )

    if media:
        media_group = MediaGroupBuilder(caption=caption)
        for file_id, media_type in media:
            media_group.add(type=media_type, media=file_id)

        await bot.send_media_group(
            chat_id=user_id,
            media=media_group.build(),
        )
    else:
        await bot.send_message(
            chat_id=user_id,
            text=caption,
            parse_mode=ParseMode.MARKDOWN,
        )

    await bot.send_message(
        chat_id=user_id,
        text=(
            "<b>🗃 Ваш пост потерял актуальность. "
            "Он больше не участвует в фильтрации в группах других людей.</b>"
        ),
        parse_mode=ParseMode.HTML,
    )

    await set_ad_status(ad_id, "expired")


async def ad_publish(
        user_id: int,
        category_id: int,
        description: str,
        price: int,
        expires_at: datetime,
        tag_ids: list[int],
        new_tag_names: list[str] | None = None,
        media: Iterable[tuple[str, MediaType]] | None = None,
) -> None:
    """
    Создает новую публикацию на канал

    :param user_id:         telegram id владельца нового поста
    :param category_id:     id категорий поста
    :param description:     текст поста
    :param price:           цена товара на посте
    :param expires_at:      дата окончания активности поста
    :param tag_ids:         id тэгов поста
    :param new_tag_names:   названия новых тегов, созданные данным пользователем
    :param media:           список медиа контента данного поста
    :return:
    """
    # TODO: реализация постинга на канале

    ad_id = await create_ad(
        user_id,
        category_id,
        description,
        price,
        expires_at,
    )

    if media:
        await add_ad_media_bulk(
            ad_id,
            media,
        )

    final_tag_ids = list(tag_ids)
    if new_tag_names:
        for name in new_tag_names:
            final_tag_ids.append(await create_tag(category_id, name))

    await add_tags_to_ad(
        ad_id,
        final_tag_ids,
    )

    category = await get_category(
        category_id,
    )
    tags = await get_tags(
        tag_ids,
    )

    data = {
        "ad_id": ad_id,
        "user_id": user_id,
        "category_name": category["name"],
        "description": description,
        "price": price,
        "tag_names": [tag['name'] for tag in tags],
        "media": media,
    }

    scheduler.add_job(
        ad_expire,
        trigger="date",
        run_date=expires_at,
        id=f"ad_expire:{ad_id}",
        name=f"ad_expire:{ad_id}",
        kwargs=data,
    )

    log.info(f"[SCHEDULER] Apscheduler started new job - 'ad_expire:{ad_id}'!")


async def is_ad_publish_on_cooldown(
        user_id: int | str,
) -> Optional[datetime]:
    """
    Проверяет, существует ли уже ждущий пост.
    Если да, возвращает время запуска, иначе None.
    """
    job = scheduler.get_job(f"ad_publish:{user_id}")

    return job.next_run_time if job else None


async def schedule_ad_publish(
        publish_at: datetime,
        user_id: int,
        category_id: int,
        description: str,
        price: int,
        expires_at: datetime,
        tag_ids: list[int],
        new_tag_names: list[str] | None = None,
        media: Iterable[tuple[str, MediaType]] | None = None,
        remove_previous: bool = False,
) -> bool:
    """
    Создает задачу публикаций поста, которая сработает в определенное время
    """
    try:
        if remove_previous:
            with contextlib.suppress(JobLookupError):
                scheduler.remove_job(f"ad_publish:{user_id}")

        data = {
            "user_id": user_id,
            "category_id": category_id,
            "description": description,
            "price": price,
            "expires_at": expires_at,
            "tag_ids": tag_ids,
            "new_tag_names": new_tag_names,
            "media": media,
        }

        scheduler.add_job(
            ad_publish,
            trigger="date",
            run_date=publish_at,
            id=f"ad_publish:{user_id}",
            name=f"ad_publish:{user_id}",
            kwargs=data,
        )

        log.info(f"[SCHEDULER] Apscheduler started new job - 'ad_publish:{user_id}'!")
        return True

    except ConflictingIdError as e:
        log.warning(f"[SCHEDULER] Failed to start apscheduler job with id 'ad_publish:{user_id}' (exists): {e}")
        return False

    except Exception as e:
        log.critical(f"[SCHEDULER] Failed to start apscheduler job with id 'ad_publish:{user_id}': {e}")
        raise


if __name__ == "__main__":
    date_string = "20/02/2026 10:30"
    format_pattern = "%d/%m/%Y %H:%M"

    datetime_object = datetime.strptime(date_string, format_pattern)
    datetime_check = datetime_object - datetime.now()

    print(datetime_object)
    print(type(datetime_object))
    print(datetime_check.days)
