# ADR 012: MCP processes get an allowlisted environment

- **Status:** Accepted
- **Date:** 2026-12-18

## Context

Every MCP process was started with a copy of the server's environment, which
includes the Django secret key, the Gemini key and the database address.

## Decision

Start from an empty environment. The MCP library adds system basics, we add
locale, temp and certificate variables, and the server row's `env` is applied
last. The builtin server, which is our own code, also gets the database, Redis,
Django and Gemini settings it needs.

Rejected: removing known secret names from a full copy, which misses any secret
added later.

## Consequences

- External servers that relied on inherited variables need them in `env`.
- This limits accidental exposure only. A malicious command still runs as the
  same operating-system user and could read the secrets by other means.
