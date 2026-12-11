from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

BTN_CONNECT = "➕ Connect Gmail"
BTN_ACCOUNTS = "📬 Accounts"
BTN_DISCONNECT = "Disconnect"


def main_menu_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        [
            [KeyboardButton(BTN_CONNECT), KeyboardButton(BTN_ACCOUNTS)],
            [KeyboardButton(BTN_DISCONNECT)],
        ],
        resize_keyboard=True,
        is_persistent=True,
        input_field_placeholder="Choose an action or type a command...",
    )


def connect_keyboard(auth_url: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "Connect Google Account",
                url=auth_url,
            )
        ]
    ])


def disconnect_accounts_keyboard(accounts: list[dict]) -> InlineKeyboardMarkup:
    buttons = [
        [
            InlineKeyboardButton(
                f"Disconnect {account['email']}",
                callback_data=f"disc:{account['_id']}",
            )
        ]
        for account in accounts
    ]

    return InlineKeyboardMarkup(buttons)


def notification_keyboard(notification_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "Reply",
                callback_data=f"n:r:{notification_id}",
            ),
            InlineKeyboardButton(
                "Mark important",
                callback_data=f"n:i:{notification_id}",
            ),
        ],
        [
            InlineKeyboardButton(
                "Skip",
                callback_data=f"n:s:{notification_id}",
            )
        ],
    ])
