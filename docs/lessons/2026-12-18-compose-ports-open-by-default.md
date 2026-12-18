# Update commands would have opened the database ports

## What happened

The documented production update commands published Postgres and Redis on every
interface. The running server had avoided this only through an uncommitted edit.

## Root cause

The safe port binding lived on the server, not in the repository.

## Rule going forward

- Fix server configuration in the repository, not with a local edit on the host.
- Before changing a running host, compare its containers and local edits with
  the files the update will use.
