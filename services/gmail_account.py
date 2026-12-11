
import asyncio
import logging
from datetime import datetime, timezone

import httpx

from utils.time import utcnow
from gmail.auth import build_gmail_service
from repositories.gmail_account import GmailAccounts

logger = logging.getLogger(__name__)

class GmailAccountService:

    async def disconnect_gmail_account(self,account: dict) -> dict:
        """
        Disconnect a Gmail account.

        The account is disabled first, then its Gmail watch is stopped
        and its Google OAuth token is revoked.
        """
        gmail_account_repo = GmailAccounts()
        marked = await gmail_account_repo.mark_disconnecting(account["_id"])
        warnings = []

        # 2. Stop Gmail push notifications.
        try:
            service = await build_gmail_service(account)

            await asyncio.to_thread(
                service.users().stop(userId="me").execute
            )

            logger.info("Stopped Gmail watch for %s", account["email"])

        except Exception:
            logger.exception(
                "Could not stop Gmail watch for %s",
                account["email"],
            )
            warnings.append("Could not stop Gmail push notifications.")

        # 3. Revoke Google OAuth access.
        token = account.get("refresh_token") or account.get("access_token")
        revoked = not token

        if token:
            try:
                async with httpx.AsyncClient(timeout=15) as client:
                    response = await client.post(
                        "https://oauth2.googleapis.com/revoke",
                        data={"token": token},
                    )
                    response.raise_for_status()

                revoked = True
                logger.info("Revoked Google OAuth access for %s", account["email"])

            except Exception:
                logger.exception(
                    "Could not revoke Google OAuth access for %s",
                    account["email"],
                )
                warnings.append("Could not revoke Google OAuth access.")
        else:
            warnings.append("No token available to revoke Google OAuth access.")

        await gmail_account_repo.disconnect_account(account["_id"], revocation_succeeded=revoked)
            
        return {
            "success": revoked,
            "warnings": warnings,
            "status": "disconnected" if revoked else "revocation_pending",
        }
