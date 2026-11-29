"""Shared Pydantic contracts for the application."""

from models.gmail_message import GmailMessage
from models.email_analysis import EmailAnalysis
from models.gmail_account import GmailAccount
from models.processed_email import ProcessedEmail
from models.email_draft import EmailDraft
from models.telegram_user import TelegramUser


__all__ = ["EmailAnalysis", "GmailMessage", "GmailAccount", "ProcessedEmail", "EmailDraft", "TelegramUser"]
