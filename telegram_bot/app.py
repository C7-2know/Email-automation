import os
from telegram.ext import Application
from telegram_bot.handler import post_init, register_handlers

def create_telegram_application():
    app = Application.builder().token(os.environ["TELEGRAM_BOT_TOKEN"]).post_init(post_init).build()
    register_handlers(app)
    return app
