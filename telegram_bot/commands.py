
from telegram import Update
from telegram.ext import ContextTypes, CommandHandler, MessageHandler, filters

from gmail.auth import get_auth_url
from repositories.users import UserRepository
from telegram_bot.keyboards import main_menu_keyboard, connect_keyboard, BTN_CONNECT, BTN_ACCOUNTS, BTN_DISCONNECT
from telegram_bot.account_handler import list_accounts


user_repository = UserRepository()


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user

    await user_repository.upsert_user(
        telegram_id=user.id,
        name=user.full_name or user.first_name,
    )

    await update.message.reply_text(
        "Welcome! Use the menu buttons below or open the Menu button to run commands.",
        reply_markup=main_menu_keyboard(),
    )


async def connect_gmail(update: Update, context: ContextTypes.DEFAULT_TYPE):
    auth_url = await get_auth_url(update.effective_user.id)

    await update.message.reply_text(
        "Click below to connect your Gmail account:",
        reply_markup=connect_keyboard(auth_url),
    )

async def handle_menu_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text

    if text == BTN_CONNECT:
        await connect_gmail(update, context)
    elif text == BTN_ACCOUNTS:
        await list_accounts(update, context)
    elif text == BTN_DISCONNECT:
        await list_accounts(update, context)
    else:
        await update.message.reply_text(
            "Unknown action. Please use the menu buttons or type a command."
        )

def register_command_handlers(application):
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("connect", connect_gmail))
    application.add_handler(MessageHandler(
        filters.Regex(r"^(➕ Connect Gmail|📬 Accounts|Disconnect)$"),
        handle_menu_button,
    ))
