import asyncio

from db.mongo import connect_to_db, close_db
from repositories.gmail_account import GmailAccounts as gmail_accounts
from gmail.pubsub import create_or_renew_watch
from dotenv import load_dotenv

load_dotenv()

async def main():
    await connect_to_db()

    try:
        repo = gmail_accounts()

        account = await repo.get_gmail_account_by_email(
            "betelhemyimamd@gmail.com"
        )

        if not account:
            print("Gmail account not found")
            return

        response = await create_or_renew_watch(account)

        print("Gmail watch registered successfully!")
        print("History ID:", response["historyId"])
        print("Expiration:", response["expiration"])

    finally:
        await close_db()


if __name__ == "__main__":
    asyncio.run(main())