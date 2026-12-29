from celery import shared_task

from chatbot.services.ingest import ingest_documents


@shared_task(name="chatbot.run_ingest")
def run_ingest(directory: str = "documents", user_id: int | None = None) -> dict:
    result = ingest_documents(directory)
    if user_id is not None:
        from django.contrib.auth import get_user_model

        from notifications.services import create_notification

        user = get_user_model().objects.filter(pk=user_id).first()
        if user:
            create_notification(
                user=user,
                title="Ingest complete",
                body=f"files={result['files']} chunks={result['chunks']}",
                kind="ingest",
            )
    return result


@shared_task(name="chatbot.process_document")
def process_document_task(document_id: int) -> str:
    """Chunk and embed an uploaded document (takes the id, never the object)."""
    from chatbot.services.documents import process_document

    return process_document(document_id)


@shared_task(name="chatbot.fail_stuck_documents")
def fail_stuck_documents_task() -> int:
    """Periodic cleanup of documents whose processing was lost."""
    from chatbot.services.documents import fail_stuck_documents

    return fail_stuck_documents()
