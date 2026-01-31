from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton


def cut_name(name: str, limit: int = 16) -> str:
    return name if len(name) <= limit else name[:limit] + "…"


def colored_ball(bool_object: bool) -> str:
    return '🟢' if bool_object else '🔴'


class IKB:
    """
    Class with inline keyboard functions for admins.
    """

    @staticmethod
    async def start_menu(is_owner: bool) -> InlineKeyboardMarkup:
        """
        Build the main admin menu.
        Includes extra options if the user is the owner.

        :param is_owner: whether the user has owner rights
        """

        keyboard = [
            [
                InlineKeyboardButton(text='📇 Пользователи', callback_data='users'),
            ],
            [
                InlineKeyboardButton(text='📝 Сообщения', callback_data='messages'),
            ],
            [
                InlineKeyboardButton(text='🔖 Регулярки', callback_data='regexes'),
            ],
            [
                InlineKeyboardButton(text='🗃 Группы', callback_data='groups'),
            ],
        ]

        if is_owner:
            keyboard.append(
                [
                    InlineKeyboardButton(text='🪪 Админы', callback_data='admins'),
                ]
            )

        return InlineKeyboardMarkup(
            inline_keyboard=keyboard,
        )

    @staticmethod
    async def back_to_clb_menu(menu: str) -> InlineKeyboardMarkup:
        keyboard = [
            [
                InlineKeyboardButton(text='◀️', callback_data=f'back_to_{menu}_menu'),
            ]
        ]

        return InlineKeyboardMarkup(
            inline_keyboard=keyboard,
        )

    '''----------------------------------------------------------------------------------------------------'''

    @staticmethod
    async def admins_menu(admins: list[dict]) -> InlineKeyboardMarkup:
        """
        Build a paginated list of admins with delete buttons.

        :param admins: list of admin entries from DB
        """

        keyboard = [
            [
                InlineKeyboardButton(text=str(admin['user_id']), callback_data='pass'),
                InlineKeyboardButton(text=str(cut_name(admin["first_name"], 20)), callback_data='pass'),
                InlineKeyboardButton(text='🗑', callback_data=f'admin_del-main:{admin['user_id']}')
            ]
            for admin in admins
        ]

        keyboard.insert(0, [
            InlineKeyboardButton(text='🆔 ID', callback_data='pass'),
            InlineKeyboardButton(text='🕵🏻‍♂️ Имя', callback_data='pass'),
            InlineKeyboardButton(text='🗑 Уволить', callback_data='pass')
        ])

        keyboard.append(
            [
                InlineKeyboardButton(text='◀️', callback_data='now_admins'),
                InlineKeyboardButton(text='➕', callback_data='admin_add'),
                InlineKeyboardButton(text='▶️', callback_data='next_admins'),
            ]
        )
        keyboard.append(
            [
                InlineKeyboardButton(text='🏠 В меню', callback_data='back_to_main_menu'),
            ]
        )

        return InlineKeyboardMarkup(
            inline_keyboard=keyboard,
        )

    @staticmethod
    async def admin_add_menu() -> InlineKeyboardMarkup:
        """
        Build menu for adding a new admin.
        """

        keyboard = [
            [
                InlineKeyboardButton(text='🔗 Получить ID админа', url='https://t.me/username_to_id_bot'),
            ],
            [
                InlineKeyboardButton(text='◀️', callback_data='back_to_admins_menu'),
            ]
        ]

        return InlineKeyboardMarkup(
            inline_keyboard=keyboard,
        )

    @staticmethod
    async def admin_add_wait_menu(admin_id: int | str) -> InlineKeyboardMarkup:
        """
        Confirmation keyboard before adding a new admin.

        :param admin_id: ID of the future admin
        """

        keyboard = [
            [
                InlineKeyboardButton(text='🚫 Отменить', callback_data='back_to_admins_menu'),
                InlineKeyboardButton(text='✅ Добавить', callback_data=f'admin_add-{admin_id}'),
            ]
        ]

        return InlineKeyboardMarkup(
            inline_keyboard=keyboard,
        )

    @staticmethod
    async def admin_del_wait_menu(admin_id: int | str) -> InlineKeyboardMarkup:
        """
        Confirmation keyboard before removing an admin.

        :param admin_id: admin ID to remove
        """

        keyboard = [
            [
                InlineKeyboardButton(text='🚫 Отменить', callback_data='back_to_admins_menu'),
                InlineKeyboardButton(text='✅ Уволить', callback_data=f'admin_del-{admin_id}'),
            ]
        ]

        return InlineKeyboardMarkup(
            inline_keyboard=keyboard,
        )

    '''----------------------------------------------------------------------------------------------------'''

    @staticmethod
    async def users_menu(users: list[dict]) -> InlineKeyboardMarkup:
        """
        Build a paginated list of users with delete buttons.

        :param users: list of user entries from DB
        """

        keyboard = [
            [
                InlineKeyboardButton(text=str(user['user_id']), callback_data='pass'),
                InlineKeyboardButton(text=str(cut_name(user['first_name'], 20)), callback_data='pass'),
                InlineKeyboardButton(text='🗑', callback_data=f'user_del-main:{user['user_id']}')
            ]
            for user in users
        ]

        keyboard.insert(0, [
            InlineKeyboardButton(text='🆔 ID', callback_data='pass'),
            InlineKeyboardButton(text='👤 Имя', callback_data='pass'),
            InlineKeyboardButton(text='🗑 Разбанить', callback_data='pass')
        ])

        keyboard.append(
            [
                InlineKeyboardButton(text='◀️', callback_data='now_users'),
                InlineKeyboardButton(text='➕', callback_data='user_add'),
                InlineKeyboardButton(text='▶️', callback_data='next_users'),
            ]
        )
        keyboard.append(
            [
                InlineKeyboardButton(text='📋 Справочник', callback_data='users_help'),
            ]
        )
        keyboard.append(
            [
                InlineKeyboardButton(text='🏠 В меню', callback_data='back_to_main_menu'),
            ]
        )

        return InlineKeyboardMarkup(
            inline_keyboard=keyboard,
        )

    @staticmethod
    async def user_add_menu() -> InlineKeyboardMarkup:
        """
        Build menu for adding a new banned user.
        """

        keyboard = [
            [
                InlineKeyboardButton(text='🔗 Получить ID пользователя', url='https://t.me/username_to_id_bot'),
            ],
            [
                InlineKeyboardButton(text='◀️', callback_data='back_to_users_menu'),
            ]
        ]

        return InlineKeyboardMarkup(
            inline_keyboard=keyboard,
        )

    @staticmethod
    async def user_add_wait_menu(user_id: int | str) -> InlineKeyboardMarkup:
        """
        Confirmation keyboard before adding a new banned user.

        :param user_id: ID of the future banned user
        """

        keyboard = [
            [
                InlineKeyboardButton(text='🚫 Отменить', callback_data='back_to_users_menu'),
                InlineKeyboardButton(text='✅ Забанить', callback_data=f'user_add-{user_id}'),
            ]
        ]

        return InlineKeyboardMarkup(
            inline_keyboard=keyboard,
        )

    @staticmethod
    async def user_del_wait_menu(user_id: int | str) -> InlineKeyboardMarkup:
        """
        Confirmation keyboard before removing a banned user.

        :param user_id: user ID to remove
        """

        keyboard = [
            [
                InlineKeyboardButton(text='🚫 Отменить', callback_data='back_to_users_menu'),
                InlineKeyboardButton(text='✅ Разбанить', callback_data=f'user_del-{user_id}'),
            ]
        ]

        return InlineKeyboardMarkup(
            inline_keyboard=keyboard,
        )

    '''----------------------------------------------------------------------------------------------------'''

    @staticmethod
    async def messages_menu(banned_messages: list[dict]) -> InlineKeyboardMarkup:
        """
        Build a paginated list of banned messages with delete buttons.

        :param banned_messages: list of banned message entries from DB
        """

        keyboard = [
            [
                InlineKeyboardButton(text=str(banned_message['id']),
                                     callback_data=f'get_banned_msg-{banned_message['id']}'),
                InlineKeyboardButton(text=str(banned_message['added_by']), callback_data='pass'),
                InlineKeyboardButton(text=str(banned_message['created_at']), callback_data='pass'),
                InlineKeyboardButton(text='🗑', callback_data=f'message_del-main:{banned_message['id']}')
            ]
            for banned_message in banned_messages
        ]

        keyboard.insert(0, [
            InlineKeyboardButton(text='🆔 ID', callback_data='pass'),
            InlineKeyboardButton(text='🆔 Автор', callback_data='pass'),
            InlineKeyboardButton(text='📅 Дата создания', callback_data='pass'),
            InlineKeyboardButton(text='🗑', callback_data='pass'),
        ])

        keyboard.append(
            [
                InlineKeyboardButton(text='◀️', callback_data='now_messages'),
                InlineKeyboardButton(text='▶️', callback_data='next_messages'),
            ]
        )
        keyboard.append(
            [
                InlineKeyboardButton(text='📋 Справочник', callback_data='messages_help'),
            ]
        )
        keyboard.append(
            [
                InlineKeyboardButton(text='🏠 В меню', callback_data='back_to_main_menu'),
            ]
        )

        return InlineKeyboardMarkup(
            inline_keyboard=keyboard,
        )

    @staticmethod
    async def message_del_wait_menu(rule_id: int | str) -> InlineKeyboardMarkup:
        """
        Confirmation keyboard before removing a banned message.

        :param rule_id: rule ID to remove
        """

        keyboard = [
            [
                InlineKeyboardButton(text='🚫 Отменить', callback_data='back_to_messages_menu'),
                InlineKeyboardButton(text='✅ Удалить', callback_data=f'rule_del-{rule_id}'),
            ]
        ]

        return InlineKeyboardMarkup(
            inline_keyboard=keyboard,
        )

    @staticmethod
    def kb_ban_media(item_id: str) -> InlineKeyboardMarkup:
        return InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="📝 В бан!", callback_data=f"ban_media:{item_id}")]
        ])

    @staticmethod
    def kb_ban_text(item_id: str) -> InlineKeyboardMarkup:
        return InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="📝 Полное совпадение", callback_data=f"ban_text_exact:{item_id}")],
            [InlineKeyboardButton(text="📝 Как подтекст", callback_data=f"ban_text_sub:{item_id}")]
        ])

    @staticmethod
    def kb_ban_links(item_id: str) -> InlineKeyboardMarkup:
        return InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="📝 Все в бан!", callback_data=f"ban_links:{item_id}")]
        ])

    '''----------------------------------------------------------------------------------------------------'''

    @staticmethod
    async def regexes_menu(regexes: list[dict]) -> InlineKeyboardMarkup:
        """
        Build a list of regexes.

        :param regexes: list of regexes entries from DB
        """

        keyboard = [
            [
                InlineKeyboardButton(text=str(regex['name']), callback_data='pass'),
                InlineKeyboardButton(text=colored_ball(regex['enabled']),
                                     callback_data=f'regex_turn-{regex['id']}'),
                InlineKeyboardButton(text=colored_ball(regex['restrict']),
                                     callback_data=f'regex_restrict-{regex['id']}'),
            ]
            for regex in regexes
        ]

        keyboard.insert(0, [
            InlineKeyboardButton(text='🔖 Описание', callback_data='pass'),
            InlineKeyboardButton(text='🔁 Вкл/Выкл', callback_data='pass'),
            InlineKeyboardButton(text='🔕 Сразу ограничить?', callback_data='pass'),
        ])

        keyboard.append(
            [
                InlineKeyboardButton(text='📋 Справочник', callback_data='regexes_help'),
            ]
        )
        keyboard.append(
            [
                InlineKeyboardButton(text='🏠 В меню', callback_data='back_to_main_menu'),
            ]
        )

        return InlineKeyboardMarkup(
            inline_keyboard=keyboard,
        )

    '''----------------------------------------------------------------------------------------------------'''

    @staticmethod
    async def groups_menu(groups: list[dict]) -> InlineKeyboardMarkup:
        """
        Build a paginated list of groups.

        :param groups: list of groups entries from DB
        """

        keyboard = [
            [
                InlineKeyboardButton(text=str(group['group_id']), callback_data='pass'),
                InlineKeyboardButton(text=str(cut_name(group['title'], 20)), callback_data='pass'),
                InlineKeyboardButton(text='🗑', callback_data=f'group_del-main:{group['group_id']}')
            ]
            for group in groups
        ]

        keyboard.insert(0, [
            InlineKeyboardButton(text='🆔 ID', callback_data='pass'),
            InlineKeyboardButton(text='📔 Название', callback_data='pass'),
            InlineKeyboardButton(text='🗑 Отключить', callback_data='pass')
        ])

        keyboard.append(
            [
                InlineKeyboardButton(text='◀️', callback_data='now_groups'),
                InlineKeyboardButton(text='➕', callback_data='group_add'),
                InlineKeyboardButton(text='▶️', callback_data='next_groups'),
            ]
        )
        keyboard.append(
            [
                InlineKeyboardButton(text='📋 Справочник', callback_data='groups_help'),
            ]
        )
        keyboard.append(
            [
                InlineKeyboardButton(text='🏠 В меню', callback_data='back_to_main_menu'),
            ]
        )

        return InlineKeyboardMarkup(
            inline_keyboard=keyboard,
        )

    @staticmethod
    async def group_add_menu() -> InlineKeyboardMarkup:
        """
        Build menu for adding a new group.
        """

        keyboard = [
            [
                InlineKeyboardButton(text='🔗 Получить ID группы', url='https://t.me/username_to_id_bot'),
            ],
            [
                InlineKeyboardButton(text='◀️', callback_data='back_to_groups_menu'),
            ]
        ]

        return InlineKeyboardMarkup(
            inline_keyboard=keyboard,
        )

    @staticmethod
    async def group_add_wait_menu(group_id: int | str) -> InlineKeyboardMarkup:
        """
        Confirmation keyboard before adding a new group.

        :param group_id: ID of the future group
        """

        keyboard = [
            [
                InlineKeyboardButton(text='🚫 Отменить', callback_data='back_to_groups_menu'),
                InlineKeyboardButton(text='✅ Подключить', callback_data=f'group_add-{group_id}'),
            ]
        ]

        return InlineKeyboardMarkup(
            inline_keyboard=keyboard,
        )

    @staticmethod
    async def group_del_wait_menu(group_id: int | str) -> InlineKeyboardMarkup:
        """
        Confirmation keyboard before removing a group.

        :param group_id: group ID to remove
        """

        keyboard = [
            [
                InlineKeyboardButton(text='🚫 Отменить', callback_data='back_to_groups_menu'),
                InlineKeyboardButton(text='✅ Отключить', callback_data=f'group_del-{group_id}'),
            ]
        ]

        return InlineKeyboardMarkup(
            inline_keyboard=keyboard,
        )
