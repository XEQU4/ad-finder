from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message


async def get_browsing_list(
        query_message: CallbackQuery | Message,
        state: FSMContext,
        browsing_list: list,
        which_list: str
) -> list:
    """
    Выдает список для клавиатуры с листанием вперед-назад

    :param query_message:   объект CallbackQuery | Message
    :param state:           состояние FSMContext
    :param browsing_list:   список из данных, с которого вовзратится текущий список для листания
    :param which_list:      tags | categories
    :return:
    """
    if isinstance(query_message, Message):
        now_name = f"now_{which_list}"
        next_name = f"next_{which_list}"

        now_index = 0
        next_index = 15 if which_list == 'tags' else 5

        await state.update_data({
            now_name: now_index,
            next_name: next_index,
        })

        return browsing_list[:15] if which_list == 'tags' else browsing_list[:5]

    btype = (
        'now' if query_message.data.startswith('now')
        else 'next' if query_message.data.startswith('next')
        else 'not'
    )

    data = await state.get_data()

    now_name = f"now_{which_list}"
    next_name = f"next_{which_list}"

    now_index = data.get(now_name, 0)
    next_index = data.get(next_name, 15 if which_list == 'tags' else 5)

    total = len(browsing_list)

    # шаг листания
    step = 15 if which_list == 'tags' else 5

    if btype == 'now':
        # шаг назад
        if now_index == 0:
            # перейти на последнюю страницу
            last_page_start = (total - 1) // step * step
            now_index = last_page_start
            next_index = min(last_page_start + step, total)
        else:
            now_index = max(now_index - step, 0)
            next_index = now_index + step

    elif btype == 'next':
        # шаг вперёд
        if next_index >= total:
            # в самое начало, цикл
            now_index = 0
            next_index = step
        else:
            now_index = now_index + step
            next_index = now_index + step
            if now_index >= total:
                # если перелистал — в начало
                now_index = 0
                next_index = step
            next_index = min(next_index, total)

    await state.update_data({
        now_name: now_index,
        next_name: next_index,
    })

    return browsing_list[now_index:next_index]
