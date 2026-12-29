# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Removed
- The old chat page and its routes (`/api/chat/`, `/api/history/`, `/api/clear/`), which needed no sign-in. Use the web app or `/api/v1/chat/`.

### Security
- MCP tool processes no longer inherit the server's environment. An external server that relied on an inherited variable now needs it set in its own `env`.
- Compose now publishes Postgres, Redis, the API and nginx on `127.0.0.1` only. Hosts that reached the app directly on port 8080 or 8001 need a reverse proxy in front.

### Added
- A Documents page (`/documents`) to upload, track and delete your own files. Uploads work by picker or drag and drop, status updates while indexing runs, and deletes ask for confirmation.
- Document uploads: signed-in users can upload `.txt` and `.md` files (up to 200 KiB, 20 documents each, 20 uploads per hour) through `/api/v1/documents/`. Documents are indexed in the background, searchable only by their owner, and can be deleted. The owner is notified when indexing finishes or fails.
- `POST /api/v1/auth/change-password/`: authenticated users of any role can change their own password. Throttled to 5 attempts per hour.
- Account page at `/account` (linked from the navbar) with a change-password form.

### Changed
- Document search and chat retrieval now return the shared collection plus the signed-in user's own ready documents. The document search tool takes the owner from the server, not from the model.
- Admin ingest replaces only the shared collection and no longer removes users' uploads.
- The nginx image accepts request bodies up to 256 KiB on `/api/`.
- The web app now renews an expired access token by itself and repeats the failed request once, including live notifications and the chat connection. You are sent to the login page only when the server refuses the renewal.
- The chat rate limit is now counted per account in Redis, resets on the clock hour, and survives restarts.
- Changing your password now signs out all other sessions. The session making the change receives a new refresh cookie. Access tokens already issued stay valid until they expire (15 minutes).
- A refresh token is now strictly single-use: if it is sent twice at once, one request gets 401.

### Fixed
- Documents whose indexing is lost, for example when a worker is killed, are now marked failed instead of staying in processing.
- Requests no longer start failing after 15 minutes until the page is reloaded.
- Logging out after the access token had expired now ends the session on the server.
- The unversioned chat routes, which need no sign-in, could read, clear and reuse a signed-in user's messages given the session ID. They now reach only messages that have no owner.
- A token refresh running at the same time as a password change can no longer produce a session that survives it.
- A login with the old password that overlaps a password change no longer receives a session.
