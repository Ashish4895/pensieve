# ADR 015: User document uploads

- **Status:** Accepted
- **Date:** 2026-12-21

## Context

Only one shared collection existed, filled by admin ingest, which deleted every
chunk before re-embedding. Users want to search their own files. Embedding uses
the server's Gemini key, and the document search tool runs in a separate process
with no knowledge of who is calling.

## Decision

1. A `Document` row per upload, owned by a user, with a status of `pending`,
   `processing`, `ready` or `failed`. Chunks link to their document; chunks with
   no document are the shared corpus.
2. Retrieval takes a user and returns shared chunks plus that user's chunks of
   `ready` documents. A missing user means shared only.
3. Admin ingest deletes only chunks with no document.
4. The file text is stored on the document row until processing finishes, then
   cleared. The file itself is never written to disk and its name is display only.
5. Chunks and the `ready` status are written in one transaction under a row lock,
   so a delete during processing leaves no chunks and the row is not recreated.
6. The search tool gets its owner from the server: `execute_tool` passes the
   caller's id to the builtin process in `PENSIVE_OWNER_ID` for that call and
   keeps only `query` and `top_k` from the model's arguments. The variable is
   removed from any inherited or configured environment first.
7. Limits: 200 KiB per file, 20 documents per user, 20 uploads per hour, 250
   chunks per document, embeddings batched 50 at a time with three attempts.

Alternatives considered:

- Embedding with the user's own provider key: spares the host's quota, but the
  keys are never stored, and processing runs in the background after the request,
  so there would be no key to use. Not all providers offer embeddings.
- Keeping files on disk or in object storage: adds cleanup and path-handling
  risk for text we only need briefly.
- An owner argument in the tool schema, checked on the server: relies on
  stripping a model-controlled value and exposes the field to the model. The
  environment variable keeps it out of the schema and the stored tool definition.

## Consequences

- Embedding spends the host's Gemini quota, so the size, count and rate limits
  are the cost control. A user can still use 20 uploads an hour.
- A worker that dies mid-task leaves a document in `processing` until the owner
  deletes it. A reaper for stale rows is not built.
- Each tool call already starts a fresh process, so per-call environment costs
  nothing extra.
- The host-level TLS proxy must allow request bodies of at least 256 KiB.
