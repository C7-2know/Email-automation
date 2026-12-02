# Developer Guide — Email Manager Agent

This guide is for someone changing or extending the project. It explains what every tracked source file owns, how data moves between files, and the safest way to begin work.

## 1. What runs in production

The application connects Gmail mailboxes to Telegram users. It is event driven:

1. A user connects an inbox through Telegram and Google OAuth.
2. Gmail watches that inbox and publishes mailbox changes to Google Cloud Pub/Sub.
3. Pub/Sub calls this application's FastAPI webhook.
4. The application asks Gmail History API which messages were added, parses each message, and records an idempotency claim in MongoDB.
5. A structured LLM classifies the message. Important messages are formatted and sent to the owning user's Telegram chat.
6. A Telegram **Reply** button can invoke a separate agent that reads the email thread and saves a draft. It does not send automatically.

The service never polls Gmail inboxes in a loop. The only periodic task renews expiring Gmail watches. Telegram polling is separate: it receives Telegram commands and button presses.

```text
Telegram /connect
  -> bot/handler.py -> gmail/auth.py -> routes/gmail.py (/oauth/callback)
  -> db/mongo.py -> gmail/pubsub.py -> Gmail users.watch()
  -> Google Pub/Sub -> routes/gmail.py (/gmail/webhook)
  -> utils/pubsub.py -> gmail/sync.py -> gmail/parser.py
  -> ai/email_analyzer.py -> MongoDB processed_emails
  -> services/notifications.py -> Telegram notification
                                  -> Reply -> ai/agent_graph.py + ai/tools.py
```

`main.py` is the composition root: it starts MongoDB, FastAPI routes, the optional Telegram application, and watch renewal. Nearly every other module is called from one of these entry points.

## 2. Repository map: every file and its connection

### Root files

| File | What it does | Connects to |
| --- | --- | --- |
| `main.py` | Creates the FastAPI app; loads `.env`; connects/disconnects MongoDB in FastAPI's lifespan; starts Telegram polling when a token exists; starts/cancels the daily watch-renewal task; registers routers. | `db/mongo.py`, `gmail/pubsub.py`, `routes/*`, `telegram_bot/app.py` |
| `requirements.txt` | Python dependencies used by the live service and tests. Install it before any run. | Python environment |
| `pytest.ini` | Pytest configuration. | `tests/` |
| `README.md` | Short operator-facing setup and run reference. | Points to the webhook flow |
| `Overall Document.md` | Broader product/system design, deployment configuration, and security notes. | Complements this developer guide |
| `Dev Guides.md` | This implementation reference. | All source modules |
| `Email-manager-agent-workflow-design.png` | Visual workflow/design asset; it has no runtime effect. | Documentation only |
| `.env` | Local secrets and configuration loaded by `main.py`. It must stay uncommitted. | Environment reads throughout the project |
| `.gitignore` | Prevents local secrets and generated files from being committed. | Git only |

### `db/`: database lifecycle and small repository helpers

| File | What it does | Called by / calls |
| --- | --- | --- |
| `db/mongo.py` | Owns the singleton async Motor client and selected database. `connect_to_db()` pings MongoDB, migrates legacy account-array records, and creates indexes. `get_collection()` is the shared collection accessor. It also looks up and upserts Gmail accounts. | Called by `main.py`, routes, sync, bot handlers, and draft tools. Uses `models/documents.py`. |

Important database rules implemented here:

- `gmail_accounts.email` is unique, so one canonical document represents one mailbox.
- `processed_emails` has unique `(account_id, gmail_message_id)`. This is the duplicate-delivery guard before an LLM call or Telegram send.
- `migrate_legacy_account_arrays()` copies old `{telegram_id, accounts: []}` records without deleting them. Do not remove it until old deployments have been deliberately migrated.
- `get_collection()` fails before startup connection. Code that uses it should execute after FastAPI lifespan starts, not at import time.

There is no `db/__init__.py` in this repository; Python uses the namespace package directory directly.

### `models/`: contracts, not an ORM

| File | What it does | Called by / calls |
| --- | --- | --- |
| `models/email.py` | Defines `GmailMessage`, the normalized parser output, and `EmailAnalysis`, the structured LLM response schema. Literal categories/priorities and `importance_score` bounds make malformed model output fail early. | Used by parser, analyzer, and sync. |
| `models/documents.py` | Defines Pydantic shapes stored in MongoDB: `GmailAccount`, `ProcessedEmail`, `EmailDraft`, and `TelegramUser`. | Used by database helpers, sync, bot handlers, and draft tools. |
| `models/__init__.py` | Re-exports the public model types for convenience. | Optional import surface; runtime code mostly imports concrete modules. |

MongoDB assigns `_id`; the Pydantic documents are converted with `model_dump()` before insertion. These models validate application-created records, but they are not a MongoDB ORM and old MongoDB records may contain extra fields.

### `routes/`: HTTP boundary

| File | What it does | Called by / calls |
| --- | --- | --- |
| `routes/system.py` | Defines `GET /`, a minimal health/welcome response using `PROJECT_NAME`. | Registered by `main.py`. |
| `routes/gmail.py` | Defines `POST /gmail/webhook` and `GET /oauth/callback`. The webhook authenticates/decodes Pub/Sub, finds the account, then synchronizes it. The callback exchanges a Google authorization code and connects the mailbox. | Registered by `main.py`; calls `utils/pubsub.py`, `db/mongo.py`, `gmail/sync.py`, `gmail/auth.py`, and notifications. |
| `routes/__init__.py` | Marks/documents the router package. | No runtime behavior. |

`/gmail/webhook` returns 503 if processing fails. That lets Pub/Sub retry a transient Gmail, database, LLM, or Telegram failure. Malformed payloads and unowned/disabled mailboxes are acknowledged as `ignored`, because retrying those would not help.

### `gmail/`: Google integration and email normalization

| File | What it does | Called by / calls |
| --- | --- | --- |
| `gmail/auth.py` | Declares Gmail scopes; creates the OAuth authorization URL with Telegram ID in OAuth `state`; exchanges the callback code; fetches the actual Gmail address; saves the account; and builds Gmail API clients from saved credentials. | `/connect` handler and OAuth route; calls `db/mongo.py`, then `gmail/pubsub.py`. |
| `gmail/pubsub.py` | Builds the fully qualified Pub/Sub topic, calls Gmail `users.watch()`, stores watch expiry/history metadata, and renews watches due within 24 hours. | OAuth connection and `main.py` maintenance loop; calls `gmail/auth.py` and MongoDB. |
| `gmail/sync.py` | The core webhook workflow. Reads Gmail History API from the saved cursor, collects `messagesAdded`, claims each message in MongoDB, fetches full content, parses/analyzes it, optionally notifies Telegram, and advances the cursor only after full success. | Called by `routes/gmail.py`; calls parser, analyzer, database, and the injected notification function. |
| `gmail/parser.py` | Safely decodes Gmail base64url MIME bodies; recursively finds parts; prefers `text/plain`, falls back to stripped `text/html`; extracts relevant headers; and limits body size to 8,000 characters. | Called only by sync; returns `GmailMessage`. |
| `gmail/__init__.py` | Package marker. | No runtime behavior. |

Two details are easy to miss:

- A Pub/Sub Gmail notification contains **only** `emailAddress` and `historyId`, not an email body or message ID. `gmail/sync.py` must use History API to learn the actual changes.
- `sync_account()` establishes a baseline if no history cursor exists. If Gmail reports cursor expiry (HTTP 404), it deliberately establishes a new baseline instead of backfilling old mail. This avoids duplicate-notification floods.

`build_gmail_service()` creates a synchronous Google API client. In webhook work, its `.execute()` calls are wrapped in `asyncio.to_thread()` so the FastAPI event loop remains responsive. Preserve that pattern for new Gmail API calls.

### `ai/`: automatic classification and optional reply drafting

| File | What it does | Called by / calls |
| --- | --- | --- |
| `ai/email_analyzer.py` | The live automatic-analysis path. Creates a Groq chat model only when called, asks for `EmailAnalysis` structured output, and applies a hard safety override: spam can never notify. | Called by `gmail/sync.py`. |
| `ai/agent_graph.py` | Builds the interactive LangGraph reply agent. The prompt requires it to read a thread and save a draft, never send. It loops between LLM and tool calls until there are no tool calls. | Created for a Telegram Reply button in `bot/handler.py`. |
| `ai/tools.py` | Builds request-scoped agent tools: `get_email_thread()` reads up to three thread messages; `save_draft()` stores a draft. `send_saved_draft()` exists for a future explicit approval flow and marks the draft sent only after Gmail succeeds. | Used by reply graph and future approval UI. |
| `ai/email_graph.py` | Older, experimental multi-step Hugging Face/LangGraph classifier. Nothing imports it in the live application. It initializes a provider client at import time and needs extra packages not listed in `requirements.txt`. Do not use it for the webhook unless it is deliberately modernized, dependency-pinned, and tested. | Currently disconnected legacy code. |
| `ai/__init__.py` | Package marker. | No runtime behavior. |

The two AI paths are intentionally separate. Automatic classification is one deterministic-temperature structured call, which keeps webhook decisions small and validates them. Reply drafting is interactive and tool-using, so it uses LangGraph. Do not let the automatic path send email or let reply drafting run without a user action.

### `services/` and `utils/`: small integration boundaries

| File | What it does | Called by / calls |
| --- | --- | --- |
| `services/notifications.py` | Creates a short-lived Telegram `Bot`, checks that a token exists, and delegates presentation to `send_email_notification()`. Lazy imports keep FastAPI route import/test paths light. | Passed into `gmail/sync.py` by `routes/gmail.py`. |
| `services/__init__.py` | Documents the services package. | No runtime behavior. |
| `utils/pubsub.py` | Base64-decodes and validates Gmail Pub/Sub payload structure. When `GMAIL_PUBSUB_AUDIENCE` is configured, it validates the Pub/Sub OIDC bearer token. | Called by the Gmail webhook route. |
| `utils/__init__.py` | Documents the utilities package. | No runtime behavior. |

Set `GMAIL_PUBSUB_AUDIENCE` in production. If it is unset, request verification is intentionally skipped to make local development possible; a public production webhook must not rely on that mode.

### `telegram_bot/` and `bot/`: Telegram command/UI boundary

| File | What it does | Called by / calls |
| --- | --- | --- |
| `telegram_bot/app.py` | Creates the `python-telegram-bot` `Application` and registers handlers. This is the entry point used by `main.py`. | `main.py` -> `telegram_bot/handler.py`. |
| `telegram_bot/handler.py` | Compatibility re-export of the actual handler functions in `bot/handler.py`. | Used by Telegram app and notification service. |
| `telegram_bot/__init__.py` | Package documentation. The name avoids shadowing the third-party `telegram` package. | No runtime behavior. |
| `bot/app.py` | Older duplicate Telegram application factory. It is not used by `main.py`. | Compatibility/legacy code. |
| `bot/handler.py` | Actual command, callback, notification-rendering, and reply-draft implementation. `/start` upserts a user; `/connect` sends OAuth link; `/accounts` lists mailbox records; `/disconnect` presents deletion buttons. Callback actions verify `telegram_id` before changing account/email data. | Called through `telegram_bot/handler.py`; calls Gmail auth, MongoDB, reply agent, and draft store. |
| `bot/__init__.py` | Package marker. | No runtime behavior. |

The Reply button currently shows a saved draft but does not expose Send/Edit/Cancel controls. `ai/tools.send_saved_draft()` is intentionally unused until an explicit user approval interface is implemented. The code duplicate (`bot/` versus `telegram_bot/`) is a cleanup target: migrate implementation into `telegram_bot/`, update imports, then remove `bot/` in one tested change.

### Tests

| File | What it verifies | Connection |
| --- | --- | --- |
| `tests/test_parser.py` | Base64url plain-text parsing, HTML-to-text fallback, and Gmail Pub/Sub payload decoding. | Unit-tests `gmail/parser.py` and `utils/pubsub.py`; no network, database, or LLM required. |

## 3. Data ownership and state transitions

| Collection | Owner/identifier | Why it exists | Important transition |
| --- | --- | --- | --- |
| `users` | Unique `telegram_id` | Telegram profile and optional interaction state. | `/start` creates/updates it. |
| `gmail_accounts` | Unique lowercase `email` | One connected mailbox, its owner, OAuth credentials, history cursor, and watch metadata. | OAuth saves it; watch creates/renews metadata; sync advances `history_id`. |
| `processed_emails` | Unique `(account_id, gmail_message_id)` | Idempotency claim plus parsed message and AI decision. | `processing` claim -> `processed` record -> optional `notified_at`. Failed processing deletes its claim for retry. |
| `email_drafts` | Unique `draft_id` | User-owned reply drafts. | `pending` -> `sent` or `cancelled` (cancel UI not implemented yet). |

The pre-analysis insert into `processed_emails` is a concurrency boundary. Do not move it below the LLM call: two Pub/Sub deliveries could then classify and notify the same message twice. Conversely, if processing fails after claiming, `sync.py` deletes the partial claim so a Pub/Sub retry can work.

## 4. Start working locally

### First-time setup

Use Python 3.10+ (the code uses `str | None` type syntax). From the project root:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
pytest -q
```

The existing tests should pass without credentials because they only test pure parsing/decoding code.

Create a local `.env` from the configuration table in `Overall Document.md` (or the repository's local template if one is added). At minimum, a real run needs:

```dotenv
MONGO_URI=mongodb://...
MONGO_DB_NAME=gmail_bot
PUBLIC_BASE_URL=https://your-public-host
GOOGLE_OAUTH_CLIENT_SECRETS=google_credentials.json
GOOGLE_CLIENT_ID=...
GOOGLE_CLIENT_SECRET=...
GOOGLE_CLOUD_PROJECT=...
GMAIL_PUBSUB_TOPIC=...
GMAIL_PUBSUB_AUDIENCE=https://your-public-host/gmail/webhook
TELEGRAM_BOT_TOKEN=...
GROQ_API_KEY=...
```

Keep the Google OAuth client-secret JSON outside Git and ensure its authorized redirect URI is exactly `PUBLIC_BASE_URL/oauth/callback`.

For an end-to-end local run, MongoDB must be reachable; Google must have Gmail API and Pub/Sub enabled; Gmail must have publisher permission on the configured topic; and Pub/Sub needs an authenticated HTTPS push subscription pointing to `PUBLIC_BASE_URL/gmail/webhook`. A tunnel such as Cloudflare Tunnel or ngrok can supply the HTTPS URL during development. Configure its OIDC audience to exactly match `GMAIL_PUBSUB_AUDIENCE`.

### Run the application

```bash
uvicorn main:app --reload
```

Then:

1. Visit `http://127.0.0.1:8000/` to confirm FastAPI is running.
2. Message the Telegram bot `/start`, then `/connect`.
3. Complete Google consent and confirm the JSON response from `/oauth/callback`.
4. Send a new email to the connected inbox.
5. Inspect `gmail_accounts`, `processed_emails`, and Telegram to trace the result.

Do not test a public `/gmail/webhook` by posting arbitrary unauthenticated data when OIDC audience validation is enabled. Test the pure decoder with pytest, or use a real authenticated Pub/Sub delivery.

### A productive change workflow

1. Find the boundary that owns the behavior before editing: route for HTTP, sync for mailbox state, parser for MIME extraction, analyzer for automatic decision rules, handler for Telegram interaction, and model/database helper for stored shape.
2. Change the relevant Pydantic contract first if a stored or exchanged field changes. Then update every producer and consumer named in the repository map.
3. Add a focused unit test with mocked external services for Gmail, MongoDB, Groq, or Telegram. Keep parser/Pub/Sub tests dependency-free where possible.
4. Run `pytest -q`. For a webhook change, also reason through duplicate delivery, retry after failure, history cursor advancement, and ownership checks.
5. Never put OAuth tokens, email bodies, or full LLM prompts in logs, test fixtures, Telegram callback data, or commits.

## 5. Common extension points

| Goal | Primary files | Design constraint |
| --- | --- | --- |
| Add an analysis field | `models/email.py`, `ai/email_analyzer.py`, `models/documents.py`, notification renderer | Validate it in `EmailAnalysis`; preserve spam override. |
| Change notify policy | `ai/email_analyzer.py` | Keep automatic decisions conservative and structured. |
| Add a Telegram button | `bot/handler.py` | Use short callback data and re-query by `_id` plus `telegram_id`; never trust client state. |
| Add draft approval/send | `bot/handler.py`, `ai/tools.py`, `models/documents.py` | Require explicit user confirmation before `send_saved_draft()`. |
| Add a Gmail operation | `gmail/auth.py` / `gmail/sync.py` | Use account-scoped credentials and `asyncio.to_thread()` for Google `.execute()`. |
| Add a collection/index | `models/documents.py`, `db/mongo.py` | Add model validation and create the index in `ensure_indexes()`. |
| Change webhook authentication | `utils/pubsub.py`, Google Pub/Sub subscription | Keep production OIDC validation enabled and deploy config/subscription changes together. |

## 6. Debugging guide

| Symptom | Start with | Likely explanation |
| --- | --- | --- |
| OAuth callback fails | `routes/gmail.py`, `gmail/auth.py`, Google redirect URI | `state` is not an integer Telegram ID, callback URI differs, or OAuth credentials/configuration are wrong. |
| Account connects but no Gmail events arrive | `gmail/pubsub.py`, `gmail_accounts` watch fields, Pub/Sub subscription | Watch was not created/renewed, Gmail publisher permission is absent, or public HTTPS push endpoint/config is wrong. |
| Webhook returns 401 | `utils/pubsub.py` and subscription OIDC settings | Missing/invalid bearer token or audience mismatch. |
| Event arrives but no message record | `gmail/sync.py`, saved `history_id` | First event may establish a baseline; cursor could have expired; Gmail History API may have no `messageAdded` entries. |
| Duplicate messages notify twice | `db/mongo.py` indexes and `sync.py` claim order | Verify the compound unique index exists and the message is claimed before analysis. |
| Important message stored but no Telegram message | `services/notifications.py`, token, Telegram chat/user | Missing token, blocked bot, Telegram API failure, or `should_notify` was false. |
| Reply cannot create draft | `bot/handler.py`, `ai/agent_graph.py`, `ai/tools.py` | Verify account ownership, Groq configuration, thread ID, and `email_drafts` insertion. |

## 7. Current technical debt to understand before refactoring

- `ai/email_graph.py` is unused legacy experimentation and has undeclared dependencies. Treat it as separate from the live classifier.
- `bot/` holds the real implementation while `telegram_bot/handler.py` re-exports it. Consolidate only with import and behavior tests.
- Watch-renewal exceptions are currently suppressed in `gmail/pubsub.py`; production should report them through deployment monitoring.
- There are only parser/Pub/Sub decoder unit tests. Add mocks and tests for webhook auth, history pagination/expiry, retry behavior, idempotency, notification delivery, and draft approval before high-risk changes.
- Tokens are currently saved as fields in MongoDB. Production deployment should use encrypted storage and tightly scoped database access.
