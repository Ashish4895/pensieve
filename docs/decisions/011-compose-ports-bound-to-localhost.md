# ADR 011: Compose ports are bound to localhost

- **Status:** Accepted
- **Date:** 2026-12-18

## Context

Both compose files published Postgres, Redis, the API and nginx on every
network interface. The database uses a default password and Redis has none, so
only the cloud firewall stood between them and the internet.

## Decision

Publish every port on `127.0.0.1`. A reverse proxy on the host terminates TLS
and forwards to nginx.

Rejected: a host-only override file, which every update command and the deploy
workflow must remember to pass; and relying on the security group alone, which
leaves no protection if one rule is wrong.

## Consequences

- The safe setting is the default for manual and automated deploys.
- A host without a reverse proxy can no longer be reached from outside.
- Other machines on a developer's network cannot reach the local stack.
