"""User document uploads: validation helpers, processing and deletion.

Processing embeds with the host's Gemini key, so every limit here also bounds
the host's embedding spend.
"""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from chatbot.models import Document, DocumentChunk
from chatbot.services.ingest import chunk_text, default_embed_batch

logger = logging.getLogger(__name__)

ALLOWED_EXTENSIONS = (".txt", ".md")
MAX_UPLOAD_BYTES = 200 * 1024
MAX_DOCUMENTS_PER_USER = 20
MAX_CHUNKS_PER_DOCUMENT = 250
EMBED_BATCH_SIZE = 50
EMBED_ATTEMPTS = 3
MAX_FILENAME_LENGTH = 120
# How long a document may sit in one state before it is given up on. Pending is
# longer because it can legitimately wait behind other work in the queue.
STUCK_AFTER = {
    Document.Status.PROCESSING: timedelta(minutes=15),
    Document.Status.PENDING: timedelta(hours=1),
}

# Messages shown to the owner. Provider errors are logged, never returned.
ERROR_TOO_MANY_CHUNKS = (
    f"This document is too long to index (more than {MAX_CHUNKS_PER_DOCUMENT} "
    "sections). Split it into smaller files."
)
ERROR_EMBEDDING = "The document could not be indexed right now. Delete it and try again later."
ERROR_UNEXPECTED = "The document could not be processed."
ERROR_NO_TEXT = "The document has no text to index."
ERROR_STUCK = "Indexing did not finish. Delete this document and upload it again."

_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")


def sanitise_filename(raw: str) -> str:
    """Return a display-only name: basename, no control characters, length capped."""
    name = _CONTROL_CHARS.sub("", (raw or "").replace("\\", "/")).split("/")[-1].strip()
    if len(name) > MAX_FILENAME_LENGTH:
        stem, dot, ext = name.rpartition(".")
        keep = MAX_FILENAME_LENGTH - len(ext) - 1
        name = f"{stem[:keep]}.{ext}" if dot and keep > 0 else name[:MAX_FILENAME_LENGTH]
    return name


def create_document(*, owner, filename: str, text: str, size_bytes: int) -> Document:
    """Create a pending document, enforcing the per-user cap without a race."""
    with transaction.atomic():
        # Serialise concurrent uploads of one user on their own row.
        type(owner).objects.select_for_update().filter(pk=owner.pk).first()
        if Document.objects.filter(owner=owner).count() >= MAX_DOCUMENTS_PER_USER:
            raise ValidationError(
                {
                    "file": [
                        f"You can keep at most {MAX_DOCUMENTS_PER_USER} documents. "
                        "Delete one first."
                    ]
                }
            )
        return Document.objects.create(
            owner=owner, filename=filename, text=text, size_bytes=size_bytes
        )


def delete_document(document: Document) -> None:
    """Remove a document and, by cascade, its chunks.

    An in-flight task finds the row gone and writes nothing.
    """
    with transaction.atomic():
        document.delete()


def _embed_all(
    chunks: list[str], embed_batch: Callable, sleep: Callable
) -> list[list[float]]:
    vectors: list[list[float]] = []
    for start in range(0, len(chunks), EMBED_BATCH_SIZE):
        batch = chunks[start : start + EMBED_BATCH_SIZE]
        for attempt in range(1, EMBED_ATTEMPTS + 1):
            try:
                result = embed_batch(batch)
                if len(result) != len(batch):
                    raise RuntimeError("embedding batch size mismatch")
                vectors.extend(result)
                break
            except Exception as exc:
                logger.warning(
                    "document.embed_retry",
                    extra={"attempt": attempt, "error_type": type(exc).__name__},
                )
                if attempt == EMBED_ATTEMPTS:
                    raise
                sleep(2 ** (attempt - 1))
    return vectors


def _fail(document_id: int, message: str) -> Document | None:
    """Mark a still-processing document failed. Returns it, or None if gone."""
    updated = Document.objects.filter(
        pk=document_id, status=Document.Status.PROCESSING
    ).update(
        status=Document.Status.FAILED,
        error=message,
        text="",
        updated_at=timezone.now(),
    )
    return Document.objects.filter(pk=document_id).first() if updated else None


def _notify(document: Document) -> None:
    from notifications.services import create_notification

    ready = document.status == Document.Status.READY
    try:
        create_notification(
            user=document.owner,
            title="Document ready" if ready else "Document failed",
            body=document.filename if ready else f"{document.filename}: {document.error}",
            kind="document",
        )
    except Exception:
        # The document state is already final; a lost notification is not fatal.
        logger.exception("document.notify_failed", extra={"document_id": document.pk})


def process_document(
    document_id: int,
    *,
    embed_batch: Callable | None = None,
    sleep: Callable = time.sleep,
) -> str:
    """Chunk and embed one pending document. Idempotent; returns the outcome."""
    embed = embed_batch or default_embed_batch
    # Claim the row so a duplicate delivery or a deleted document does nothing.
    claimed = Document.objects.filter(
        pk=document_id, status=Document.Status.PENDING
    ).update(status=Document.Status.PROCESSING, updated_at=timezone.now())
    if not claimed:
        logger.info("document.process_skipped", extra={"document_id": document_id})
        return "skipped"

    text = Document.objects.values_list("text", flat=True).get(pk=document_id)
    try:
        chunks = chunk_text(text)
        if not chunks:
            failed = _fail(document_id, ERROR_NO_TEXT)
        elif len(chunks) > MAX_CHUNKS_PER_DOCUMENT:
            failed = _fail(document_id, ERROR_TOO_MANY_CHUNKS)
        else:
            vectors = _embed_all(chunks, embed, sleep)
            failed = None
            with transaction.atomic():
                # Lock the row: a concurrent delete either finished (row gone,
                # nothing written) or waits for this commit and cascades.
                doc = (
                    Document.objects.select_for_update()
                    .select_related("owner")
                    .filter(pk=document_id, status=Document.Status.PROCESSING)
                    .first()
                )
                if doc is None:
                    return "gone"
                DocumentChunk.objects.bulk_create(
                    DocumentChunk(
                        document=doc,
                        source_name=doc.filename,
                        content=content,
                        embedding=vector,
                    )
                    for content, vector in zip(chunks, vectors, strict=True)
                )
                doc.status = Document.Status.READY
                doc.error = ""
                doc.text = ""
                doc.chunk_count = len(chunks)
                doc.save()
            _notify(doc)
            logger.info(
                "document.ready",
                extra={"document_id": document_id, "chunks": len(chunks)},
            )
            return "ready"
    except Exception as exc:
        logger.error(
            "document.failed",
            extra={"document_id": document_id, "error_type": type(exc).__name__},
        )
        failed = _fail(document_id, ERROR_EMBEDDING)
        if failed is None:
            return "gone"

    if failed is None:
        return "gone"
    _notify(failed)
    return "failed"


def fail_stuck_documents() -> int:
    """Fail documents whose processing was lost. Returns how many were failed.

    A worker that is killed mid-task, or a queued task that disappears, leaves
    the row unfinished forever. Each update re-checks status and age, so a
    document that finishes in the meantime is left alone, and a late task for a
    failed one does nothing.
    """
    now = timezone.now()
    failed = 0
    for status, limit in STUCK_AFTER.items():
        stale = {"status": status, "updated_at__lt": now - limit}
        for document_id in Document.objects.filter(**stale).values_list(
            "pk", flat=True
        ):
            updated = Document.objects.filter(pk=document_id, **stale).update(
                status=Document.Status.FAILED,
                error=ERROR_STUCK,
                text="",
                updated_at=now,
            )
            if not updated:
                continue
            failed += 1
            logger.warning(
                "document.stuck_failed",
                extra={"document_id": document_id, "stuck_status": status},
            )
            document = (
                Document.objects.select_related("owner").filter(pk=document_id).first()
            )
            if document:
                _notify(document)
    return failed
