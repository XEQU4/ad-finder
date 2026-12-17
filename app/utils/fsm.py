from aiogram.fsm.state import State, StatesGroup


class CategoryAdd(StatesGroup):
    wait_category_name = State()


class AdAdd(StatesGroup):
    wait_category = State()
    wait_medias = State()
    wait_description = State()
    wait_price = State()
    wait_tags = State()
    wait_new_tags = State()
    wait_publish_date = State()
    confirm = State()


class AdFilter(StatesGroup):
    wait_category = State()
    wait_tags = State()
    wait_price = State()
