
from telegram_bot.keyboards import notification_keyboard


async def send_email_notification(bot, account: dict, processed: dict):
    priority = processed.get("priority", "Low").capitalize()

    priority_labels = {
        "High": "🔴 HIGH PRIORITY",
        "Medium": "🟡 MEDIUM PRIORITY",
        "Low": "LOW PRIORITY",
    }

    priority_label = priority_labels.get(priority, "OTHER")
    category = processed.get("category", "Notification")

    text = (
        f"{priority_label}\n"
        f"{category}\n"
        f"{'─' * 25}\n\n"
        f"Gmail account: {account['email']}\n\n"
        f"From: {processed.get('sender', 'Unknown')}\n"
        f"Subject: {processed.get('subject', 'No subject')}\n\n"
        f"{processed.get('summary', '')}"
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
        reply_markup=notification_keyboard(notification_id),
    )
