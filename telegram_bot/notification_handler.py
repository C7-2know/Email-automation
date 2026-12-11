
from bson import ObjectId
from telegram import Update
from telegram.ext import ContextTypes, CallbackQueryHandler

from db.mongo import get_collection
from repositories.gmail_account import GmailAccounts
from gmail.auth import build_gmail_service
# from ai.agent_graph import build_reply_agent
# from langchain_core.messages import HumanMessage


async def handle_notification_button(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
):
    query = update.callback_query
    user_id = update.effective_user.id

    await query.answer()

    _, action, notification_id = query.data.split(":", 2)

    if not ObjectId.is_valid(notification_id):
        await query.message.reply_text("Invalid notification.")
        return

    notification = await get_collection("processed_emails").find_one({
        "_id": ObjectId(notification_id),
        "telegram_id": user_id,
    })

    if not notification:
        await query.message.reply_text(
            "This notification is no longer available."
        )
        return

    if action == "i":
        await get_collection("processed_emails").update_one(
            {"_id": notification["_id"]},
            {"$set": {"marked_important": True}},
        )

        await query.edit_message_reply_markup(reply_markup=None)
        await query.message.reply_text("Marked as important.")
        return

    if action == "s":
        await query.edit_message_reply_markup(reply_markup=None)
        await query.message.reply_text("Skipped.")
        return

    # if action == "r":
    #     await query.edit_message_reply_markup(reply_markup=None)
    #     await query.message.reply_text("Drafting reply...")

    #     account_repo = GmailAccounts()

    #     account = await account_repo.get_gmail_account_by_id(
    #         str(notification["account_id"]),
    #         telegram_id=user_id,
    #     )

    #     if not account:
    #         await query.message.reply_text(
    #             "The connected account is no longer available."
    #         )
    #         return

    #     gmail_service = await build_gmail_service(account)
    #     agent = await build_reply_agent(gmail_service, user_id)

    #     result = await agent.ainvoke({
    #         "messages": [
    #             HumanMessage(
    #                 content=(
    #                     f"Draft a reply to thread {notification['thread_id']}. "
    #                     "Use get_email_thread then save_draft."
    #                 )
    #             )
    #         ]
    #     })

    #     draft_id = next(
    #         (
    #             str(message.content).split("DRAFT_SAVED:")[-1].strip()
    #             for message in result["messages"]
    #             if "DRAFT_SAVED:" in str(getattr(message, "content", ""))
    #         ),
    #         "",
    #     )

    #     draft = await get_collection("email_drafts").find_one({
    #         "draft_id": draft_id,
    #         "telegram_id": user_id,
    #     })

    #     if not draft:
    #         await query.message.reply_text("Could not prepare a draft reply.")
    #         return

    #     await query.message.reply_text(
    #         f"Draft reply ready:\n\n"
    #         f"To: {draft['to']}\n"
    #         f"Subject: {draft['subject']}\n\n"
    #         f"{draft['body']}"
    #     )


def register_notification_handlers(application):
    application.add_handler(
        CallbackQueryHandler(
            handle_notification_button,
            pattern=r"^n:",
        )
    )
