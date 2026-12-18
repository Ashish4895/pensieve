# ADR 013: Count the chat rate limit per account in Redis

- **Status:** Accepted
- **Date:** 2026-12-18

## Context

The limit was a dictionary in one process, keyed by client address. It reset on
every restart, was not shared between processes, never dropped old keys, and
signed-in users could reset it by changing address.

## Decision

Count in the Redis cache with a fixed one-hour window. Signed-in users are keyed
by account, signed-out callers by address. If Redis is unavailable the request
fails rather than running unlimited, because each chat uses the server's key.

Alternatives: a sliding window on a Redis sorted set, which is more exact but
needs a raw client; and DRF throttles, which would not cover the unversioned
route through the same service.

## Consequences

- Up to twice the limit can pass around an hour boundary.
- The address for signed-out callers comes from `X-Forwarded-For`, which the
  server trusts from any source, so it can be spoofed.
