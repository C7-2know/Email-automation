
from telegram import Update
from telegram.ext import ContextTypes, CommandHandler, CallbackQueryHandler

from repositories.gmail_account import GmailAccounts
from services.gmail_account import GmailAccountService
from telegram_bot.keyboards import disconnect_accounts_keyboard


async def list_accounts(update: Update, context: ContextTypes.DEFAULT_TYPE):
    account_repo = GmailAccounts()

    accounts = await account_repo.get_gmail_accounts_by_telegram_id(
        update.effective_user.id
    )

    if not accounts:
        await update.message.reply_text(
            "You haven't connected any Gmail accounts yet.\n\n"
            "Use /connect to add an account."
        )
        return

    connected = [
        account for account in accounts
        if account.get("enabled", True)
        and account.get("status", "connected") == "connected"
    ]

    disconnected = [
        account for account in accounts
        if account not in connected
    ]

    lines = []

    if connected:
        lines.extend(["CONNECTED ACCOUNTS ✅", ""])

        for index, account in enumerate(connected, 1):
            lines.append(f"{index}. {account['email']}")

        lines.append("")

    if disconnected:
        lines.extend(["___    ___" * 6, ""])
        lines.extend(["DISCONNECTED ACCOUNTS ⏸️", ""])

        for index, account in enumerate(disconnected, 1):
            lines.append(f"{index}. {account['email']}")

    if connected:
        message = "\n".join(lines)
        message += "\n\nSelect an account below if you want to disconnect it."

        await update.message.reply_text(
            message,
            reply_markup=disconnect_accounts_keyboard(connected),
        )
    else:
        message = "\n".join(lines)
        message += "\n\nNo connected accounts. Use /connect to add one."

        await update.message.reply_text(message)


async def disconnect(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await list_accounts(update, context)


async def handle_disconnect_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user_id = update.effective_user.id

    await query.answer()

    account_id = query.data.split(":", 1)[1]

    account_repo = GmailAccounts()
    account_service = GmailAccountService()

    account = await account_repo.get_gmail_account_by_id(
        account_id,
        telegram_id=user_id,
    )

    if not account:
        await query.edit_message_text("Account not found.")
        return

    if not account.get("enabled", True):
        await query.edit_message_text("This account is already disconnected.")
        return

    result = await account_service.disconnect_gmail_account(account)

    if result.get("success"):
        message = f"{account['email']} has been disconnected."
    else:
        message = (
            f"Disconnection of {account['email']} is incomplete. "
            "Google access revocation may need to be retried."
        )

    await query.edit_message_text(message)


def register_account_handlers(application):
    application.add_handler(CommandHandler("accounts", list_accounts))
    application.add_handler(CommandHandler("disconnect", disconnect))

    application.add_handler(
        CallbackQueryHandler(
            handle_disconnect_button,
            pattern=r"^disc:",
        )
    )
