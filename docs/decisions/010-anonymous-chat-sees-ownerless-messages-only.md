# ADR 010: Anonymous chat reaches ownerless messages only

- **Status:** Accepted
- **Date:** 2026-12-18

## Context

The unversioned routes `/api/chat/`, `/api/history/` and `/api/clear/` need no
sign-in. The shared message query treated "no user" as "do not filter by owner",
so a session ID was enough to reach a signed-in user's messages.

## Decision

A caller with no user matches only messages that have no owner. The rule lives in
the shared query, so it covers reading, clearing and the history sent to the model.

Alternative not taken for now: remove the unversioned routes and the old template
page that uses them. That is a product change and can follow separately.

## Consequences

- Signed-in users' messages are reachable only through the authenticated API.
- The old page keeps working.
- Anonymous chat still needs no sign-in, ownerless messages are still reachable
  by session ID, and anonymous requests still use the server's embedding key.
