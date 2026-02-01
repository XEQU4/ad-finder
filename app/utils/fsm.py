from aiogram.fsm.state import StatesGroup, State


class CategoryAdd(StatesGroup):
    wait_category_name = State()
    confirm = State()


class AdAdd(StatesGroup):
    wait_category_name = State()
    wait_tags = State()
    wait_medias = State()
    wait_description = State()
    wait_price = State()
    wait_publish_date = State()
    confirm = State()


class AdGroup(StatesGroup):
    wait_group_id = State()
    confirm = State()


class AdFilter(StatesGroup):
    wait_category_name = State()
    wait_tags = State()
    confirm = State()
