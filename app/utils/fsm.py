from aiogram.fsm.state import State, StatesGroup


class CategoryAdd(StatesGroup):
    wait_category_name = State()


class AdminAdd(StatesGroup):
    wait_user = State()


class Transfer(StatesGroup):
    wait_owner = State()
    confirm = State()


class ChannelEdit(StatesGroup):
    wait_channel = State()


class AdAdd(StatesGroup):
    wait_category = State()
    wait_content = State()
    wait_description = State()
    wait_price = State()
    wait_contact = State()
    wait_tags = State()
    wait_new_tags = State()
    wait_publish_date = State()
    wait_time_pick = State()
    wait_duration = State()
    confirm = State()


class Reschedule(StatesGroup):
    wait_time = State()


class FilterEdit(StatesGroup):
    wait_category = State()
    wait_tags = State()
    wait_price = State()


class Select(StatesGroup):
    choose_groups = State()
    choose_mode = State()
