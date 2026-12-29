"""Documents whose processing was lost are failed by a periodic task."""

from datetime import timedelta

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.utils import timezone

from chatbot.models import Document, DocumentChunk
from chatbot.services.documents import (
    ERROR_STUCK,
    fail_stuck_documents,
    process_document,
)
from chatbot.tasks import fail_stuck_documents_task
from notifications.models import Notification

pytestmark = pytest.mark.django_db


@pytest.fixture
def owner():
    return get_user_model().objects.create_user(
        email="stuck@example.com", password="StrongPass123!"
    )


def make(owner, status, age):
    document = Document.objects.create(
        owner=owner, filename="a.txt", size_bytes=5, text="hello", status=status
    )
    Document.objects.filter(pk=document.pk).update(updated_at=timezone.now() - age)
    return document


@pytest.mark.parametrize(
    ("status", "age"),
    [("processing", timedelta(minutes=16)), ("pending", timedelta(minutes=61))],
)
def test_stale_document_is_failed_and_owner_told(owner, status, age):
    document = make(owner, status, age)

    assert fail_stuck_documents() == 1

    document.refresh_from_db()
    assert (document.status, document.error, document.text) == (
        "failed",
        ERROR_STUCK,
        "",
    )
    assert Notification.objects.filter(user=owner, kind="document").count() == 1
    assert fail_stuck_documents() == 0


@pytest.mark.parametrize(
    ("status", "age"),
    [
        ("processing", timedelta(minutes=14)),
        ("pending", timedelta(minutes=59)),
        ("ready", timedelta(days=2)),
        ("failed", timedelta(days=2)),
    ],
)
def test_other_documents_are_left_alone(owner, status, age):
    document = make(owner, status, age)

    assert fail_stuck_documents() == 0

    document.refresh_from_db()
    assert document.status == status


def test_claiming_an_old_pending_document_restarts_its_clock(owner):
    document = make(owner, "pending", timedelta(minutes=59))

    def embed(batch):
        # The cleanup running during embedding must not fail this document.
        assert fail_stuck_documents() == 0
        return [[0.1] * 3072 for _ in batch]

    assert process_document(document.pk, embed_batch=embed) == "ready"


def test_late_task_for_a_failed_document_writes_nothing(owner):
    document = make(owner, "pending", timedelta(hours=2))
    fail_stuck_documents()

    assert process_document(document.pk, embed_batch=lambda b: []) == "skipped"
    assert not DocumentChunk.objects.filter(document=document).exists()


def test_cleanup_is_scheduled():
    scheduled = {entry["task"] for entry in settings.CELERY_BEAT_SCHEDULE.values()}

    assert fail_stuck_documents_task.name in scheduled
