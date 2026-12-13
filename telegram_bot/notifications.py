import html
from telegram_bot.keyboards import notification_keyboard
from telegram.constants import Parse_mode


async def send_email_notification(bot, account: dict, processed: dict):
    priority = processed.get("priority", "Low").capitalize()

    priority_labels = {
        "High": "🔴 HIGH PRIORITY",
        "Medium": "🟡 MEDIUM PRIORITY",
        "Low": "LOW PRIORITY",
    }

    priority_label = priority_labels.get(priority, "OTHER")
    category = processed.get("category", "Notification")
    sender = html.escape(processed.get("sender", "Unknown"))
    subject = html.escape(processed.get("subject", "No subject"))
    summary = html.escape(processed.get("summary", "No summary available."))

    original_body = processed.get("body") or "No original message available."
    max_length = 2500
    if len(original_body) > max_length:
        original_body = original_body[:max_length] + "..."

    orginal_body = html.escape(original_body)

    text = (
        f"📩 <b>New Email</b> ---> Gmail account: {account['email']}\n\n"
        f"{priority_label}\n"
        f"{category}\n"
        f"{'─' * 25}\n\n"
        
        f"From: {processed.get('sender', 'Unknown')}\n"
        f"Subject: {processed.get('subject', 'No subject')}\n\n"
        f"{processed.get('summary', '')}"
        "📖 <b>Original Email</b>\n"
        f"<blockquote expandable>{original_body}</blockquote>"
    )

    action = processed.get("action")
    if action and action.lower() != "none":
        text += f"\n\nAction: {action}"

    deadline = processed.get("deadline")
    if deadline and deadline.lower() != "none":
        text += f"\nDeadline: {deadline}"

    notification_id = str(processed["_id"])

    await bot.send_message(
        chat_id=account["telegram_id"],
        text=text,
        parse_mode=Parse_mode.HTML,
        reply_markup=notification_keyboard(notification_id),
        disable_web_page_preview=True
    )
