# ADR 016: Fail documents whose processing was lost

- **Status:** Accepted
- **Date:** 2026-12-23

## Context

A killed worker or a lost queue message leaves a document `pending` or
`processing` forever. It keeps the page polling and counts toward the owner's
limit.

## Decision

Celery beat runs a task every 5 minutes that marks such documents `failed`:
15 minutes in `processing`, or 1 hour in `pending`. The owner is notified.

Alternatives: late acknowledgement so the broker redelivers, which would repeat
a task that crashes the worker; and re-queueing stale rows, which needs an
attempt counter to avoid the same loop and would spend embedding quota again.

## Consequences

- The owner deletes and re-uploads; nothing is retried automatically.
- A queue backed up for over an hour would fail documents still waiting in it.
- Without Celery beat and a worker, stuck documents stay as they are.
