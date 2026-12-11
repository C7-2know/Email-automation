from telegram import BotCommand, MenuButtonCommands

COMMANDS = [
    BotCommand("start", "Show welcome message & menu"),
    BotCommand("connect", "Add a Gmail account"),
    BotCommand("accounts", "View connected accounts"),
    BotCommand("disconnect", "Disconnect a Gmail account"),
]


async def post_init(application):
    await application.bot.set_my_commands(COMMANDS)
    await application.bot.set_chat_menu_button(
        menu_button=MenuButtonCommands()
    )
