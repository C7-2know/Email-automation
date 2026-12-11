from pymongo import ReturnDocument

from db.mongo import get_collection
from utils.time import utcnow
from models.gmail_account import GmailAccount
from datetime import datetime, timezone
from bson import ObjectId

class GmailAccounts:       

    async def get_gmail_account_by_email(self, email: str) -> dict:
        """Retrieve a Gmail account document by email address."""
        collection = get_collection("gmail_accounts")
        account = await collection.find_one({"email": email.lower()})
        if not account:
            raise ValueError(f"No Gmail account found for email: {email}")
        return account

    async def get_gmail_account_by_id(self, account_id: str, telegram_id: int | None=None) -> dict:
        """Retrieve a Gmail account document by its ID."""
        collection = get_collection("gmail_accounts")
        query = {"_id": ObjectId(account_id)}
        if telegram_id is not None:
            query["telegram_id"] = telegram_id
        account = await collection.find_one(query)
        if not account:
            raise ValueError(f"No Gmail account found for ID: {account_id}")
        return account

    async def get_gmail_accounts_by_telegram_id(self, telegram_id: int) -> list[dict]:
        """Retrieve all Gmail account documents for a given Telegram user ID."""
        collection = get_collection("gmail_accounts")
        return await collection.find({"telegram_id": telegram_id}).to_list(length=None)

    async def create_or_update_gmail_account(self, telegram_id: int, email: str, credentials):
        """Upsert one independent account per mailbox (not an array per user)."""
        now = utcnow()
        collection = get_collection("gmail_accounts")
        account = GmailAccount(
            telegram_id=telegram_id, 
            email=email.lower(),
            access_token=credentials.token,
            refresh_token=credentials.refresh_token,
            token_expiry=credentials.expiry.isoformat() if credentials.expiry else None,
            updated_at=now,
            status="connected",
        ).model_dump(exclude_none=True)
        saved_account = await collection.find_one_and_update(
            {"email": email.lower()}, {"$set": account, "$setOnInsert": {"created_at": now}}, upsert=True, return_document=ReturnDocument.AFTER
        )
        return saved_account

    async def update_tokens(self, account_id, access_token, refresh_token, token_expiry: datetime | None):
        update_data = {
            "access_token": access_token,
            "token_expiry": token_expiry,
            "updated_at": datetime.now(timezone.utc)
        }
        if refresh_token:
            update_data["refresh_token"] = refresh_token

        collection = get_collection("gmail_accounts")
        await collection.update_one(
            {"_id":ObjectId(account_id)},
            {"$set":update_data},
        )

    async def mark_disconnecting(self, account_id: str):
        """Mark a Gmail account as disconnecting."""
        collection = get_collection("gmail_accounts")
        await collection.update_one(
            {"_id": account_id},
            {
                "$set": {
                    "enabled": False,
                    "status": "disconnecting",
                    "updated_at": utcnow(),
                }
            },
        )

    async def disconnect_account(self, account_id: str, revocation_succeeded: bool) -> dict:
        """Disconnect a Gmail account."""
        collection = get_collection("gmail_accounts")
        update_data ={
                "$set": {
                    "enabled": False,
                    "status": "disconnected",
                    "disconnected_at": utcnow(),
                    "updated_at": utcnow(),
                },
                "$unset": {
                    "watch_expiration": "",
                    "watch_topic": "",
                }
            }
        
        if revocation_succeeded:
            update_data["$unset"].update(
                {
                    "access_token": "",
                    "refresh_token": "",
                    "token_expiry": ""
                },
            )
        return await collection.update_one(
            {"_id": ObjectId(account_id)},
            update_data
        )