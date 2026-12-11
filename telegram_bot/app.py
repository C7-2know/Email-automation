import os
from telegram.ext import Application
from telegram_bot.config import post_init
from telegram_bot.account_handler import register_account_handlers
from telegram_bot.notification_handler import register_notification_handlers
from telegram_bot.commands import register_command_handlers

def create_telegram_application():
    app = Application.builder().token(os.environ["TELEGRAM_BOT_TOKEN"]).post_init(post_init).build()
    register_account_handlers(app)
    register_notification_handlers(app)
    register_command_handlers(app)
    return app
