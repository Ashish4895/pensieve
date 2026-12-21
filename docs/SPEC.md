# Pensieve specification

Living description of what the system does today. Update it with any change to
behavior, endpoints, roles or architecture.

## What it does

Pensieve answers questions about a document collection held on the server.
Signed-in users chat through a React app using their own LLM API key (Gemini,
OpenAI or OpenRouter). The server retrieves matching chunks with Gemini
embeddings and pgvector and adds them to the prompt.

## Components

- Django and DRF backend served over ASGI (`services/backend`).
- Vite, React and TypeScript app (`services/frontend`).
- Postgres with pgvector; Redis for cache, Celery broker and results.
- Celery worker and beat containers. No periodic tasks are scheduled.
- nginx in front of the app, API and WebSocket in the Compose stack. All
  published ports are bound to `127.0.0.1`; a host reverse proxy serves the
  public.

## Roles

Roles are `user`, `admin` and `super_admin`. Registration creates a `user`.
The backend enforces permissions.

| Capability | user | admin | super_admin |
|------------|------|-------|-------------|
| Chat, notifications, own password | yes | yes | yes |
| List tools, set personal tool preferences | yes | yes | yes |
| Start document ingest | no | yes | yes |
| Manage MCP server connections | no | yes | yes |
| Change the builtin server or tool catalog flags | no | no | yes |

## API

Most `/api/v1/` endpoints answer with
`{"success", "message", "data", "errors"}`. The notification stream returns
server-sent events. OpenAPI is at `/api/schema/` and `/api/docs/`.

### Auth (`/api/v1/auth/`)

| Method and path | Access | Notes |
|-----------------|--------|-------|
| `POST register/` | public | Returns access token and user; sets cookies |
| `POST login/` | public | Same response as register |
| `POST refresh/` | refresh cookie and CSRF token | Returns access token; rotates the cookie |
| `POST logout/` | refresh cookie and CSRF token | Blacklists and clears the cookie |
| `POST change-password/` | signed in | `current_password`, `new_password`; 5 per hour |
| `GET me/` | signed in | Current user |

### Chat and ingest (`/api/v1/`)

| Method and path | Access | Notes |
|-----------------|--------|-------|
| `POST chat/` | signed in, `X-API-Key` | Optional `X-Provider`, `X-Model` |
| `GET chat/history/` | signed in, `X-API-Key` | Own messages for `session_id` |
| `POST chat/clear/` | signed in, `X-API-Key` | Own messages for `session_id` |
| `POST ingest/` | admin, super_admin | Queues ingest of `documents/`; 3 per hour |

### Notifications (`/api/v1/notifications/`)

| Method and path | Access | Notes |
|-----------------|--------|-------|
| `GET` (root) | signed in | Own notifications |
| `GET stream/` | signed in | SSE; accepts `?access=<token>` |
| `POST <id>/read/` | signed in | Own notification |

### Tools (`/api/v1/tools/`)

| Method and path | Access |
|-----------------|--------|
| `GET` (root) | signed in |
| `PATCH <id>/preference/` | signed in |
| `GET`, `POST servers/` | admin, super_admin |
| `PATCH`, `DELETE servers/<id>/` | admin, super_admin (builtin: super_admin edits, no delete) |
| `POST servers/<id>/discover/` | admin, super_admin |
| `PATCH <id>/catalog/` | super_admin |

### Other routes

- WebSocket `ws/v1/chat/?token=<access>`: ping and pong only; closes with 4401
  when unauthenticated.
- Legacy unversioned routes `/api/chat/`, `/api/history/`, `/api/clear/` used by the
  old template page. They need no sign-in and reach only messages with no
  owner. Also `/admin/`.

## Key flows

**Sessions.** The access token lasts 15 minutes and is kept in memory by the web
app. The refresh token lasts 7 days in an HttpOnly, SameSite=Lax cookie scoped to
`/api/v1/auth/`, and is rotated and blacklisted on each refresh.

**Token renewal in the web app.** A request refused with `token_not_valid`
triggers one refresh and is repeated once. Other 401s, such as a missing or
wrong provider API key, do not. Login, register, refresh and logout send no
access token and are never repeated. Only one refresh runs at a time, across
tabs where the browser supports Web Locks. Before reconnecting, the notification
stream and chat socket refresh an expired token. A refresh refused with 401 or
403 clears the session, chat messages and stored API key and shows the login
page; a network or server error leaves the user signed in.

**Password change.** Requires the current password and a new one that differs and
passes Django's validators. All of the user's refresh tokens are revoked and the
caller gets a new one. Access tokens already issued stay valid until they expire.
A rejected request changes nothing.

**Chat.** The message and session history go to the chosen provider, with up to
three retrieved chunks. With Gemini, enabled MCP tools can be called. The user's
API key is sent per request and not stored.

**Ingest.** Reads `.txt` and `.md` files from the server's `documents/` folder,
replaces all stored chunks, and notifies the user who started it.

## Web app

Routes: `/login`, `/register`, `/` (chat), `/notifications`, `/tools`,
`/account` (change password).

## Tool processes

MCP servers start with an allowlisted environment. External servers get only
system basics plus the `env` set on the server. This is not a sandbox: a server
still runs as the application's operating-system user.

## Current limitations

- Users cannot upload documents; one shared collection serves everyone.
- The chat rate limit uses fixed clock hours, so a burst across the boundary can
  use two windows. Signed-out callers are counted by an address the client can
  influence.
- In browsers without Web Locks (including pages served over plain HTTP from a
  host other than localhost), tabs cannot coordinate refreshes. A refused one is
  retried once, but a collision can still sign a tab out.
- A reopened notification stream replays all notifications, because the server
  reads the last event ID only from the header. The web app drops duplicates.
- Sessions are revoked only by the change-password endpoint, not by password
  changes made in Django admin or by `python run.py setup`.
