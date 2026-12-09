# Agent instructions

## Project overview

This is a Python Gmail-to-Telegram notifier. Gmail mailbox-change events arrive through Pub/Sub at `/gmail/webhook`; the app uses Gmail History API to find new messages, stores processing state in MongoDB, analyzes messages, and sends Telegram notifications.

## Project conventions

- Keep the existing module boundaries: Gmail integration in `gmail/`, HTTP routes in `routes/`, persistence in `db/` and `repositories/`, application services in `services/`, and Telegram integration in `telegram_bot/`.
- The Telegram package is intentionally named `telegram_bot/`. Do not create a local `telegram/` package, since it would shadow the third-party `python-telegram-bot` package.
- Keep webhook processing idempotent and preserve the existing deduplication and Gmail history-cursor behavior. An expired history cursor is reset to the received Pub/Sub history ID; do not backfill old messages by default.
- Treat email content and webhook payloads as untrusted input. Avoid logging message bodies, OAuth tokens, credentials, or other secrets.
- Read configuration from the project's existing environment/configuration patterns. Never commit real credentials or modify `.env` files containing secrets.
- Prefer focused changes that fit the current async Python and FastAPI style. Avoid adding dependencies unless the task needs them.

## Running and checks

- Install dependencies with `python -m pip install -r requirements.txt`.
- Start the app locally with `uvicorn main:app --reload`.
- Run the test suite with `pytest` when asked to verify a change.

## Change guidance

- Update relevant documentation when changing setup, OAuth scopes, webhook behavior, or operational configuration.
- Preserve user changes already present in the working tree; do not discard or overwrite unrelated files.
