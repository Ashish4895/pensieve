# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Security
- MCP tool processes no longer inherit the server's environment. An external server that relied on an inherited variable now needs it set in its own `env`.
- Compose now publishes Postgres, Redis, the API and nginx on `127.0.0.1` only. Hosts that reached the app directly on port 8080 or 8001 need a reverse proxy in front.

### Added
- `POST /api/v1/auth/change-password/`: authenticated users of any role can change their own password. Throttled to 5 attempts per hour.
- Account page at `/account` (linked from the navbar) with a change-password form.

### Changed
- The web app now renews an expired access token by itself and repeats the failed request once, including live notifications and the chat connection. You are sent to the login page only when the server refuses the renewal.
- The chat rate limit is now counted per account in Redis, resets on the clock hour, and survives restarts.
- Changing your password now signs out all other sessions. The session making the change receives a new refresh cookie. Access tokens already issued stay valid until they expire (15 minutes).
- A refresh token is now strictly single-use: if it is sent twice at once, one request gets 401.

### Fixed
- Requests no longer start failing after 15 minutes until the page is reloaded.
- Logging out after the access token had expired now ends the session on the server.
- The unversioned chat routes, which need no sign-in, could read, clear and reuse a signed-in user's messages given the session ID. They now reach only messages that have no owner.
- A token refresh running at the same time as a password change can no longer produce a session that survives it.
- A login with the old password that overlaps a password change no longer receives a session.
