# ADR 014: Refresh expired access tokens in the web client

- **Status:** Accepted
- **Date:** 2026-12-21

## Context

The access token lasts 15 minutes, and the web app refreshed only when it
loaded, so requests then failed until a reload. Each refresh token works exactly
once. A 401 does not always concern the session: chat returns it for a missing or
invalid provider API key. The notification stream and chat socket carry the token
in the URL, and neither tells the browser that an expired token was the reason a
connection was refused.

## Decision

1. Refresh when a request is refused with 401 and `errors.code` is
   `token_not_valid`, then repeat it once. The server refuses such a request
   before acting on it, so repeating a POST is safe.
2. All refreshes, including the one at startup, go through one module
   (`lib/session.ts`). Concurrent callers share it, and Web Locks serialise it
   across tabs.
3. Requests that set or clear the refresh cookie (login, register, logout,
   password change) take the same lock, so a late refresh cannot bring back a
   replaced session.
4. Login and logout start a new session generation. Work from an earlier
   generation is discarded. A refresh that returns a different user ends the
   session in that tab.
5. The store is updated through registered callbacks, which avoids an import
   cycle.
6. Long-lived connections check the token's age before reconnecting and back off
   between attempts.

Rejected alternatives: refreshing on a timer, which is unreliable in background
tabs and after sleep and still needs a fallback; refreshing on every 401, which
would treat a bad API key as an expired session; and RTK Query's re-authorising
base query, as the app does not use RTK Query.

## Consequences

- A session lasts as long as the refresh token keeps rotating.
- A refresh can delay login or logout until it finishes or times out after 15
  seconds.
- Without Web Locks, tabs can collide. A refused refresh is retried once, which
  narrows the gap without closing it.
- A new notification stream cannot send `Last-Event-ID`, so the server replays
  and the client drops duplicates.
