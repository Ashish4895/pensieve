# ADR 017: Remove the old chat page and its routes

- **Status:** Accepted
- **Date:** 2026-12-29

## Context

A server-rendered chat page and three unversioned routes worked without signing
in. Anyone could use them on the public site, spending the host's embedding quota
and reading shared documents through the answers. The web app does not use them.

## Decision

Delete the page, its static files, views and URLs. Chat is only under
`/api/v1/chat/`, which needs a signed-in user.

Alternative: keep the routes and require a sign-in, which would duplicate the
versioned API with a second authentication style.

## Consequences

- Breaking for anything that called the old routes.
- Ownerless messages stay in the database and are no longer reachable over HTTP.
- `ChatService` still accepts no user, and then sees only ownerless data.
- Without a packaged web app the server now has no page at `/`.
