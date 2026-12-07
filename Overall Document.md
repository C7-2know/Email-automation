# Email Manager Agent — Overall System Document

## 1. What the system does

Email Manager Agent connects one or more Gmail inboxes to one Telegram user. It automatically detects Gmail mailbox changes, reads newly added messages through the Gmail API, filters and analyzes those messages with an LLM, and sends only important messages to Telegram.

The objective is to reduce email noise while still surfacing messages that need attention, such as interviews, work requests, account-security warnings, financial problems, and deadlines.

This is an event-driven system. It does **not** run a background loop that repeatedly fetches inbox messages. Gmail tells Google Cloud Pub/Sub that a watched mailbox changed; Pub/Sub pushes that event to the FastAPI application; the application then uses Gmail History API to discover the actual new messages.

## 2. System architecture

```text
Telegram user
    │ /connect
    ▼
Google OAuth consent
    │
    ▼
FastAPI OAuth callback ──► MongoDB gmail_accounts
    │                              │
    │                              ▼
    └──────────────────────► Gmail users.watch()
                                      │
                                      ▼
                             Google Cloud Pub/Sub topic
                                      │ push
                                      ▼
                              POST /gmail/webhook
                                      │
                                      ▼
                         Gmail History API + messages.get
                                      │
                                      ▼
                    Duplicate check → structured LLM analysis
                                      │
                         important?  │ no → store only
                                      ▼ yes
                            Telegram notification
```

## 3. Main folders and responsibilities

| Location | Responsibility |
| --- | --- |
| `main.py` | Builds the FastAPI application, registers routes, and manages startup/shutdown. |
| `routes/` | HTTP endpoints: system endpoint and Gmail OAuth/Pub/Sub routes. |
| `utils/pubsub.py` | Safely decodes Pub/Sub data and validates an optional OIDC identity token. |
| `gmail/auth.py` | Gmail OAuth URL creation, OAuth callback handling, and Gmail API service construction. |
| `gmail/pubsub.py` | Gmail `users.watch()` creation and renewal. |
| `gmail/sync.py` | History API synchronization, de-duplication, message processing, and history cursor updates. |
| `gmail/parser.py` | Converts Gmail MIME payloads to safe readable text. |
| `ai/email_analyzer.py` | One structured LLM analysis call for automatic notification decisions. It does not use LangGraph. |
| `ai/agent_graph.py` and `ai/tools.py` | Isolated LangGraph-based reply-draft workflow. |
| `models/` | Shared Pydantic contracts for email data and MongoDB documents. |
| `db/mongo.py` | MongoDB connection, indexes, legacy account migration, and account repository helpers. |
| `telegram_bot/` | Telegram application entry point and handler package. It is deliberately not named `telegram/`, which would shadow the third-party library. |
| `services/notifications.py` | Sends an important processed email to Telegram. |

The older `bot/` package remains as the current handler implementation behind `telegram_bot/`. It should be moved fully into `telegram_bot/` in a future cleanup, then removed after imports are updated.

## 4. Development-side implementation flow

### 4.1 Application startup

1. `main.py` loads environment variables from `.env`.
2. FastAPI starts its lifespan handler.
3. `db.mongo.connect_to_db()` connects to MongoDB.
4. Existing legacy Gmail documents in the old `{ telegram_id, accounts: [] }` format are copied into the new one-document-per-account layout. Legacy documents are not deleted.
5. MongoDB indexes are ensured.
6. If `TELEGRAM_BOT_TOKEN` is configured, the Telegram application starts polling Telegram updates. This polling is for Telegram commands only; it is not Gmail polling.
7. A daily maintenance task starts. Its only job is to renew expiring Gmail watches.

### 4.2 Connecting a Gmail account

1. User sends `/connect` in Telegram.
2. The bot generates a Google OAuth authorization URL in `gmail/auth.py`.
3. The user grants Gmail permissions in Google.
4. Google redirects to `GET /oauth/callback` with `code` and `state`.
5. The application exchanges the code for credentials and asks Gmail for the mailbox email address.
6. A `GmailAccount` document is stored/upserted in `gmail_accounts`.
7. `gmail/pubsub.create_or_renew_watch()` calls Gmail `users.watch()` with the configured Pub/Sub topic.
8. Gmail returns a `historyId` and watch expiration. The application stores these as the initial synchronization baseline and renewal metadata.

### 4.3 Gmail message notification processing

1. Gmail publishes a mailbox change to the configured Google Cloud Pub/Sub topic.
2. Pub/Sub sends an HTTP push request to `POST /gmail/webhook`.
3. `utils.pubsub.verify_pubsub_request()` validates the OIDC bearer token when `GMAIL_PUBSUB_AUDIENCE` is configured.
4. `decode_gmail_pubsub_payload()` decodes the base64 message data and extracts:
   - `emailAddress`
   - `historyId`
5. The route finds the owned Gmail account by `emailAddress`.
6. `gmail/sync.py` calls `users.history.list()` from the account's stored history cursor and gathers `messagesAdded` IDs.
7. For each message ID it calls `messages.get(format="full")` and parses the message.
8. Before any LLM call, it inserts a `ProcessedEmail` claim. The unique `(account_id, gmail_message_id)` index prevents duplicate delivery processing.
9. `ai/email_analyzer.analyze_email()` submits the normalized text to one structured-output LLM call.
10. The result and message metadata are saved to `processed_emails`.
11. If `should_notify` is true, `services.notifications.notify_telegram()` sends a formatted Telegram message.
12. Only after all discovered messages process successfully is the account `history_id` advanced.

### 4.4 Duplicate and history-expiration behavior

Pub/Sub can deliver the same mailbox event more than once. Gmail History API can also describe overlapping changes. The unique `processed_emails` index makes the workflow idempotent: an existing message record is skipped before LLM analysis and Telegram delivery.

If Gmail returns HTTP 404 because the stored history cursor has expired, the service stores the incoming notification history ID as a new baseline and does not backfill old mail. This deliberately avoids a burst of duplicate notifications. New events after the baseline are processed normally.

### 4.5 Watch renewal

Gmail watches expire. `main.watch_renewal_loop()` runs once every 24 hours and calls `renew_expiring_watches()` for enabled accounts whose watch will expire in the next 24 hours. This task only renews `users.watch()` subscriptions; it never reads inboxes. In production it can be replaced with a Cloud Scheduler job.

## 5. Data models

Pydantic models are centralized under `models/`.

### `models/email.py`

- `GmailMessage`: normalized message returned by the Gmail parser.
- `EmailAnalysis`: LLM output contract:
  - spam status
  - category
  - priority
  - importance score from 0 to 1
  - notification decision
  - concise summary, suggested action, and deadline

### `models/documents.py`

- `GmailAccount`: one mailbox and its encrypted-at-rest-by-deployment OAuth token fields, history cursor, watch state, and owning Telegram user.
- `ProcessedEmail`: idempotency record, extracted message fields, LLM analysis, and notification status.
- `EmailDraft`: a saved reply draft belonging to one Telegram user.
- `TelegramUser`: a Telegram user profile and interaction state.

MongoDB uses these models when records are created and stores their serialized dictionaries. MongoDB's `_id` is assigned by MongoDB and is not exposed through public API responses.

## 6. User guide

### Start and connect

1. Open the project Telegram bot.
2. Send `/start` to register your Telegram account.
3. Send `/connect`.
4. Open the supplied Google link.
5. Select a Gmail account and grant the requested permissions.
6. Return to Telegram after the confirmation page appears.

Repeat `/connect` for work, personal, university, or any other Gmail inbox. All connected inboxes can notify the same Telegram chat.

### View and remove accounts

- `/accounts` lists every connected Gmail account and whether it is enabled.
- `/disconnect` displays account-specific disconnect buttons. A user can only remove their own connected accounts.

### Receiving automatic notifications

Users do not need to ask the bot to check email. When a connected inbox receives a message judged important, the bot sends a notification showing the account, sender, subject, concise summary, optional action, and optional deadline.

The buttons use a short internal notification reference rather than Gmail IDs or tokens. Users can mark a notification important or skip it. Reply drafting is handled through the isolated LangGraph reply-agent path.

### What should normally notify

- Interview or job invitation
- Work/client request that needs action
- Deadline or appointment
- Important university/application notice
- Financial payment problem
- Account/security alert
- Important personal message

### What should normally not notify

- Advertisements and promotions
- Generic newsletters
- Social-media notifications
- Routine automated notices
- Obvious spam

The LLM is instructed to be conservative and not treat the word “urgent” alone as a reason to notify.

## 7. Required services and configuration

Copy `.env.example` to `.env` and set the following values:

| Variable | Purpose |
| --- | --- |
| `MONGO_URI` | MongoDB connection URI. |
| `MONGO_DB_NAME` | MongoDB database name; defaults to `gmail_bot`. |
| `PUBLIC_BASE_URL` | Public HTTPS base URL; OAuth callback is `/oauth/callback`. |
| `GOOGLE_OAUTH_CLIENT_SECRETS` | Path to Google OAuth web-client JSON credentials. |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | OAuth client values used for credential refresh. |
| `GOOGLE_CLOUD_PROJECT` | Google Cloud project that owns the Pub/Sub topic. |
| `GMAIL_PUBSUB_TOPIC` | Full Pub/Sub topic name or topic short name. |
| `GMAIL_PUBSUB_AUDIENCE` | Expected OIDC audience for an authenticated push subscription. |
| `TELEGRAM_BOT_TOKEN` | Token for the Telegram bot. |
| `GROQ_API_KEY` | API key used by the analyzer and reply agent. |
| `EMAIL_ANALYZER_MODEL` | Optional automatic-analyzer model override. |
| `REPLY_AGENT_MODEL` | Optional reply-agent model override. |

Never commit `.env`, OAuth client secrets, Gmail access tokens, or refresh tokens.

## 8. Google Cloud and Gmail setup

1. Create a Google Cloud project.
2. Enable Gmail API and Pub/Sub API.
3. Create a Pub/Sub topic.
4. Grant Gmail's documented publisher service account permission to publish to that topic.
5. Create an authenticated Pub/Sub push subscription whose endpoint is `https://YOUR_HOST/gmail/webhook`.
6. Configure the push subscription's OIDC audience to match `GMAIL_PUBSUB_AUDIENCE`.
7. Create a Google OAuth web client and add `https://YOUR_HOST/oauth/callback` as an authorized redirect URI.
8. Place the OAuth client JSON in the configured location.

For local development, expose the FastAPI server through a HTTPS tunnel and use the tunnel address as `PUBLIC_BASE_URL` and the Pub/Sub push endpoint.

## 9. Run and test

```bash
python -m pip install -r requirements.txt
uvicorn main:app --reload
pytest -q
```

The third-party package is `python-telegram-bot`, which imports as `telegram`. Therefore the application package is called `telegram_bot`, not `telegram`.

## 10. Security and operational notes

- OAuth tokens are sensitive. Do not log, return, or place them in Telegram callback data.
- Pub/Sub OIDC verification is enabled when `GMAIL_PUBSUB_AUDIENCE` is set; set it in production.
- Each notification callback looks up a stored record and checks `telegram_id` ownership before modifying data.
- Gmail API calls are synchronous client calls and are executed through `asyncio.to_thread()` where used in the webhook path to avoid blocking FastAPI's event loop.
- Log safe identifiers such as mailbox address, message ID, history ID, and error class. Do not log message bodies or secrets.

## 11. Current implementation notes and next development work

- The automatic pipeline is implemented as a normal Python service and does not use LangGraph.
- The interactive reply agent is isolated from automatic classification and uses request-scoped Gmail tools rather than global Gmail service state.
- The reply button currently creates/displays a draft. Add explicit Send, Edit, and Cancel draft buttons wired to `send_saved_draft()` to complete the approval workflow.
- Finish moving the existing handler implementation from legacy `bot/` into `telegram_bot/`, then delete `bot/` once all imports are migrated.
- Add unit tests for webhook authentication, account lookup, history synchronization, duplicate processing, notification decisions, and watch renewal with Gmail/Mongo/LLM/Telegram mocks.

## 12. Progress update — 2026-11-02

The requested work order is Telegram connection first, then Gmail connection. This update is based on a source and documentation review; no live Telegram, Google, MongoDB, Pub/Sub, or LLM credentials/services were exercised.

### Telegram connection: current state and remaining work

The bot application factory and `/start`, `/connect`, `/accounts`, `/disconnect`, and notification callback handlers exist. `main.py` starts Telegram polling when `TELEGRAM_BOT_TOKEN` is set. The live handlers still reside in `bot/handler.py`; `telegram_bot/handler.py` only re-exports them. The project has no Telegram-specific automated tests.

Recommended sequence:

1. Create a Telegram bot in BotFather: send `/newbot`, follow the prompts, and copy the bot token. Set `TELEGRAM_BOT_TOKEN` in the local `.env` file. Set `MONGO_URI` too; the Telegram handlers store and query users/accounts in MongoDB. Do not paste the token into source files or commit `.env`.
2. Install the project dependencies from the repository root with `python -m pip install -r requirements.txt`. Start the app in one terminal with `uvicorn main:app --reload`. Startup connects to MongoDB; if the bot token is set, it also initializes Telegram polling. Keep this terminal running and check it for startup errors.
3. In Telegram, open the bot using its BotFather username and press **Start** or send `/start`. Confirm the bot replies with its command help. The handler upserts your Telegram user ID in MongoDB's `users` collection. Send `/accounts`; with no Gmail accounts connected, the expected reply is `No accounts connected. Use /connect to add one.` This verifies basic Telegram polling, command routing, and the database reads/writes.
4. Send `/connect`. The expected result is a Google authorization link. This verifies Telegram command routing and local OAuth URL generation; completing that link requires the Google OAuth setup in the Gmail section below. Do not expect a successful Gmail connection if the Google client configuration or public callback URL is not configured.
5. With zero connected Gmail accounts, `/disconnect` only shows the empty account-list response; it does not display disconnect buttons. To verify the disconnect button itself, first complete Gmail OAuth for a test account (or create a disposable test account record through an approved development fixture), send `/accounts`, and press that account's **Disconnect** button. Confirm the account is removed and `/accounts` returns the empty-state message. Use only a test account because disconnect deletes its account record.
6. To complete OAuth locally, expose the FastAPI server over HTTPS with ngrok. Install ngrok using its official instructions, authenticate it once with your ngrok account, then run `ngrok http 8000` in a second terminal while Uvicorn is running. Copy the HTTPS forwarding URL (for example, `https://abc123.ngrok-free.app`) into `.env` as `PUBLIC_BASE_URL`. Add the exact callback URL `https://abc123.ngrok-free.app/oauth/callback` to the Google OAuth web client's authorized redirect URIs. Restart Uvicorn after changing `.env`; configure the Pub/Sub push endpoint and OIDC audience as described in the Google Cloud setup section before expecting Gmail notifications. A temporary ngrok URL can change when the tunnel restarts, so update both app and Google configuration if it changes.
7. Add focused tests for command registration, user upsert, account ownership checks, and callback behavior with mocked Telegram updates and MongoDB. Cover malformed/unknown callback data and callbacks for another user's records. Run these after tests are implemented with `pytest -q` from the repository root.
8. Move the handler implementation into `telegram_bot/handler.py`, update imports, and remove the legacy `bot/` package after the moved implementation is verified. This removes the current duplicate package boundary.
9. Decide whether the reply-draft flow is in the first Telegram milestone. If yes, add explicit draft review/edit/cancel/send controls; sending must require a clear user action. `send_saved_draft()` exists, but there is no send UI, and `EmailDraft.status` currently has no `cancelled` transition wired to a handler.

### Gmail connection: current state and remaining work

OAuth URL generation/callback, account persistence, Gmail watch creation/renewal, Pub/Sub decoding/authentication, History API synchronization, MIME parsing, idempotency, and notification delivery are implemented. The only checked-in tests cover parsing and Pub/Sub payload decoding. End-to-end Gmail operation still depends on Google OAuth credentials, Gmail API and Pub/Sub setup, an externally reachable HTTPS callback, MongoDB, and configured analyzer/Telegram services.

After the Telegram milestone:

1. Configure the Google OAuth web client, Gmail API, Pub/Sub topic and publisher permission, authenticated push subscription, callback redirect URI, and all documented environment variables. Run the connection flow with a real Gmail test account.
2. Fix OAuth `state` handling before treating the callback as production-ready: the current state is only the Telegram user ID, with no signed/one-time validation. Use an unpredictable, expiring state value bound server-side to the initiating Telegram user.
3. Make watch setup outcome visible. `handle_oauth_callback()` logs and suppresses watch creation errors, while the callback reports the account as connected; users can therefore see success even though message delivery is not armed. Persist a watch error/status and communicate partial setup clearly, then provide a retry path.
4. Review credential refresh lifecycle. Gmail clients are built from stored credentials, but refreshed access tokens/expiry are not visibly written back after API calls. Persist refreshed credentials safely, and ensure production storage encryption/secret management is actually configured; MongoDB itself does not encrypt these fields at the application layer.
5. Add mocked tests for OAuth/state, account ownership, watch create/renew, webhook identity verification, history pagination/expiry, duplicate delivery, retry behavior, LLM notification decisions, and Telegram send failures. Then run an end-to-end test with a test mailbox and a real Pub/Sub push.

### Review notes

- `README.md` and the developer guide describe setup and architecture, but the repo currently contains no `.env.example`; the overall document references one. Add a sanitized template before onboarding or deployment.
- The active Telegram code can be reached through the compatibility re-export, so package consolidation is cleanup rather than a blocker to basic bot startup.
- No application code or tests were changed during this review; this document is the progress artifact for the requested update.
