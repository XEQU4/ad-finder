from aiogram.fsm.state import StatesGroup, State


class AdminAdd(StatesGroup):
    wait_admin_id = State()
    confirm = State()


class AdminDel(StatesGroup):
    confirm = State()


class GroupAdd(StatesGroup):
    wait_group_id = State()
    confirm = State()


class GroupDel(StatesGroup):
    confirm = State()


class MessageDel(StatesGroup):
    confirm = State()


class UserAdd(StatesGroup):
    wait_user_id = State()
    confirm = State()


class UserDel(StatesGroup):
    confirm = State()
