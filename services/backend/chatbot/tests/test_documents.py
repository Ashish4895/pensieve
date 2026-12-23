"""User document uploads: API, processing, and per-owner search."""

from io import BytesIO
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from rest_framework.test import APIClient

from chatbot.models import Document, DocumentChunk
from chatbot.rag_helper import visible_chunks
from chatbot.services.documents import (
    MAX_CHUNKS_PER_DOCUMENT,
    MAX_DOCUMENTS_PER_USER,
    MAX_UPLOAD_BYTES,
    process_document,
)
from chatbot.services.ingest import ingest_documents
from notifications.models import Notification

User = get_user_model()
URL = "/api/v1/documents/"
VEC = [0.1] * 3072


def fake_embed(batch):
    return [VEC for _ in batch]


@pytest.fixture(autouse=True)
def local_throttle_cache(settings, request):
    settings.CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": request.node.nodeid,
        }
    }


@pytest.fixture(autouse=True)
def no_celery():
    with patch("chatbot.document_views.process_document_task") as task:
        yield task


def make_user(email="a@example.com"):
    return User.objects.create_user(email=email, password="StrongPass123!")


def client_for(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def upload(client, name="note.txt", content=b"hello world " * 30):
    return client.post(
        URL, {"file": SimpleUploadedFile(name, content)}, format="multipart"
    )


def make_doc(owner, status=Document.Status.READY, text="", chunks=1, name="d.txt"):
    doc = Document.objects.create(
        owner=owner, filename=name, size_bytes=5, status=status, text=text
    )
    for i in range(chunks if status == Document.Status.READY else 0):
        DocumentChunk.objects.create(
            document=doc, source_name=name, content=f"c{i}", embedding=VEC
        )
    return doc


# --- upload ---------------------------------------------------------------


@pytest.mark.django_db
def test_upload_success_returns_202_envelope_and_enqueues(no_celery):
    user = make_user()
    response = upload(client_for(user))

    assert response.status_code == 202
    body = response.json()
    assert body["success"] is True and body["errors"] is None
    data = body["data"]
    assert set(data) == {
        "id", "filename", "size_bytes", "status", "error",
        "chunk_count", "created_at", "updated_at",
    }  # fmt: skip
    assert data["status"] == "pending" and data["error"] is None
    assert data["filename"] == "note.txt"
    doc = Document.objects.get(pk=data["id"])
    assert doc.owner == user and doc.text.startswith("hello world")
    no_celery.delay.assert_called_once_with(doc.id)


@pytest.mark.django_db
def test_upload_strips_bom_and_sanitises_filename():
    user = make_user()
    response = upload(client_for(user), "../../etc/Evil.MD", b"\xef\xbb\xbfhi there")

    assert response.status_code == 202
    doc = Document.objects.get()
    assert doc.filename == "Evil.MD"
    assert doc.text == "hi there"


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("name", "content", "fragment"),
    [
        ("note.pdf", b"text", "Only .txt and .md"),
        ("noext", b"text", "Only .txt and .md"),
        ("note.txt", b"", "empty"),
        ("note.txt", b"  \n\t ", "empty"),
        ("note.txt", b"\xff\xfe\x00bad", "UTF-8"),
        ("note.txt", b"a" * (MAX_UPLOAD_BYTES + 1), "larger than 200 KiB"),
    ],
)
def test_upload_validation_errors(name, content, fragment, no_celery):
    response = upload(client_for(make_user()), name, content)

    assert response.status_code == 400
    body = response.json()
    assert body["success"] is False and body["data"] is None
    assert fragment in body["errors"]["file"][0]
    assert Document.objects.count() == 0
    no_celery.delay.assert_not_called()


@pytest.mark.django_db
def test_upload_missing_file_is_400():
    response = client_for(make_user()).post(URL, {}, format="multipart")

    assert response.status_code == 400
    assert "file" in response.json()["errors"]


@pytest.mark.django_db
def test_upload_rejects_huge_declared_body_without_reading_it():
    response = client_for(make_user()).post(
        URL,
        {"file": SimpleUploadedFile("a.txt", b"x")},
        format="multipart",
        CONTENT_LENGTH=str(5 * 1024 * 1024),
    )

    assert response.status_code == 400
    assert "larger than" in response.json()["errors"]["file"][0]


@pytest.mark.django_db
def test_upload_limit_per_user():
    user = make_user()
    for i in range(MAX_DOCUMENTS_PER_USER):
        make_doc(user, name=f"{i}.txt")
    other = make_user("b@example.com")

    response = upload(client_for(user))

    assert response.status_code == 400
    assert "at most 20" in response.json()["errors"]["file"][0]
    assert upload(client_for(other)).status_code == 202


@pytest.mark.django_db
def test_upload_requires_authentication():
    response = APIClient().post(
        URL, {"file": SimpleUploadedFile("a.txt", b"x")}, format="multipart"
    )

    assert response.status_code == 401
    assert response.json()["success"] is False
    assert APIClient().get(URL).status_code == 401
    assert APIClient().get(f"{URL}1/").status_code == 401
    assert APIClient().delete(f"{URL}1/").status_code == 401


@pytest.mark.django_db
def test_upload_is_throttled_but_listing_is_not(monkeypatch):
    from rest_framework.throttling import ScopedRateThrottle

    # The scoped throttle reads its rates once at class level.
    monkeypatch.setattr(
        ScopedRateThrottle,
        "THROTTLE_RATES",
        {**ScopedRateThrottle.THROTTLE_RATES, "document_upload": "2/hour"},
    )
    client = client_for(make_user())

    assert upload(client).status_code == 202
    assert upload(client).status_code == 202
    assert upload(client).status_code == 429
    for _ in range(5):
        assert client.get(URL).status_code == 200


def test_upload_throttle_rate_is_configured(settings):
    assert settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]["document_upload"] == "20/hour"


@pytest.mark.django_db
def test_enqueue_failure_marks_document_failed(no_celery):
    no_celery.delay.side_effect = ConnectionError("redis://secret@host")

    response = upload(client_for(make_user()))

    assert response.status_code == 202
    data = response.json()["data"]
    assert data["status"] == "failed"
    assert "secret" not in data["error"]


# --- list / get / delete --------------------------------------------------


@pytest.mark.django_db
def test_list_returns_only_own_documents_newest_first():
    a, b = make_user(), make_user("b@example.com")
    first = make_doc(a, name="first.txt")
    second = make_doc(a, name="second.txt")
    make_doc(b, name="theirs.txt")

    response = client_for(a).get(URL)

    assert response.status_code == 200
    results = response.json()["data"]["results"]
    assert [r["id"] for r in results] == [second.id, first.id]


@pytest.mark.django_db
def test_get_own_and_cross_user_404():
    a, b = make_user(), make_user("b@example.com")
    doc = make_doc(a)

    assert client_for(a).get(f"{URL}{doc.id}/").json()["data"]["id"] == doc.id
    cross = client_for(b).get(f"{URL}{doc.id}/")
    missing = client_for(b).get(f"{URL}999999/")
    assert cross.status_code == missing.status_code == 404
    assert cross.json()["message"] == missing.json()["message"]
    assert cross.json()["success"] is False


@pytest.mark.django_db
def test_delete_removes_document_and_chunks_and_is_owner_only():
    a, b = make_user(), make_user("b@example.com")
    doc = make_doc(a, chunks=3)

    assert client_for(b).delete(f"{URL}{doc.id}/").status_code == 404
    assert Document.objects.filter(pk=doc.id).exists()
    assert DocumentChunk.objects.count() == 3

    response = client_for(a).delete(f"{URL}{doc.id}/")

    assert response.status_code == 200
    assert response.json()["data"] is None and response.json()["success"] is True
    assert not Document.objects.exists()
    assert DocumentChunk.objects.count() == 0


# --- processing -----------------------------------------------------------


@pytest.mark.django_db
def test_processing_success_creates_chunks_and_notifies():
    user = make_user()
    doc = make_doc(user, Document.Status.PENDING, text="word " * 300)

    assert process_document(doc.id, embed_batch=fake_embed) == "ready"

    doc.refresh_from_db()
    assert doc.status == "ready" and doc.text == "" and doc.error == ""
    assert doc.chunk_count == doc.chunks.count() >= 3
    note = Notification.objects.get(user=user)
    assert note.kind == "document" and doc.filename in note.body


@pytest.mark.django_db
def test_processing_batches_embedding_calls():
    doc = make_doc(make_user(), Document.Status.PENDING, text="word " * 4000)
    sizes = []

    def embed(batch):
        sizes.append(len(batch))
        return fake_embed(batch)

    process_document(doc.id, embed_batch=embed)

    assert max(sizes) > 1 and len(sizes) < doc.chunks.count()


@pytest.mark.django_db
def test_processing_failure_is_generic_and_leaves_no_chunks():
    user = make_user()
    doc = make_doc(user, Document.Status.PENDING, text="word " * 300)
    calls = []

    def boom(_batch):
        calls.append(1)
        raise RuntimeError("API key AIza-SECRET rejected")

    assert process_document(doc.id, embed_batch=boom, sleep=lambda _s: None) == "failed"

    doc.refresh_from_db()
    assert doc.status == "failed" and doc.text == ""
    assert "AIza" not in doc.error and "SECRET" not in doc.error
    assert len(calls) == 3  # bounded retries
    assert DocumentChunk.objects.count() == 0
    note = Notification.objects.get(user=user)
    assert note.kind == "document" and "AIza" not in note.body
    assert client_for(user).get(f"{URL}{doc.id}/").json()["data"]["error"] == doc.error


@pytest.mark.django_db
def test_processing_retries_then_succeeds():
    doc = make_doc(make_user(), Document.Status.PENDING, text="short text")
    attempts = []

    def flaky(batch):
        attempts.append(1)
        if len(attempts) < 2:
            raise RuntimeError("transient")
        return fake_embed(batch)

    assert process_document(doc.id, embed_batch=flaky, sleep=lambda _s: None) == "ready"


@pytest.mark.django_db
def test_processing_fails_beyond_chunk_cap():
    doc = make_doc(
        make_user(), Document.Status.PENDING, text="x" * (400 * (MAX_CHUNKS_PER_DOCUMENT + 5))
    )

    def never(_batch):
        raise AssertionError("must not embed")

    assert process_document(doc.id, embed_batch=never) == "failed"
    doc.refresh_from_db()
    assert doc.status == "failed" and "too long" in doc.error


@pytest.mark.django_db
def test_processing_skips_non_pending_and_missing():
    done = make_doc(make_user())
    assert process_document(done.id, embed_batch=fake_embed) == "skipped"
    assert process_document(424242, embed_batch=fake_embed) == "skipped"


@pytest.mark.django_db
def test_delete_during_processing_leaves_no_orphans_and_no_resurrection():
    user = make_user()
    doc = make_doc(user, Document.Status.PENDING, text="word " * 300)

    def embed_then_delete(batch):
        Document.objects.filter(pk=doc.id).delete()
        return fake_embed(batch)

    assert process_document(doc.id, embed_batch=embed_then_delete) == "gone"
    assert not Document.objects.exists()
    assert DocumentChunk.objects.count() == 0
    assert not Notification.objects.exists()


@pytest.mark.django_db
def test_failure_after_delete_does_not_resurrect():
    doc = make_doc(make_user(), Document.Status.PENDING, text="word " * 300)

    def delete_then_fail(_batch):
        Document.objects.filter(pk=doc.id).delete()
        raise RuntimeError("x")

    assert process_document(doc.id, embed_batch=delete_then_fail, sleep=lambda _s: None) == "gone"
    assert not Document.objects.exists()


# --- retrieval isolation --------------------------------------------------


@pytest.mark.django_db
def test_visible_chunks_isolate_owners_and_statuses():
    a, b = make_user(), make_user("b@example.com")
    shared = DocumentChunk.objects.create(source_name="s", content="shared", embedding=VEC)
    mine = make_doc(a, name="mine.txt").chunks.get()
    theirs = make_doc(b, name="theirs.txt").chunks.get()
    pending = make_doc(a, Document.Status.PENDING, name="p.txt")
    failed = make_doc(a, Document.Status.FAILED, name="f.txt")
    # Even if chunks lingered on a document that is not ready, they stay hidden.
    for doc in (pending, failed):
        DocumentChunk.objects.create(document=doc, source_name="x", content="x", embedding=VEC)

    assert set(visible_chunks(a)) == {shared, mine}
    assert set(visible_chunks(b)) == {shared, theirs}
    assert set(visible_chunks(None)) == {shared}


@pytest.mark.django_db
def test_visible_chunks_treat_anonymous_user_as_shared_only():
    from django.contrib.auth.models import AnonymousUser

    owner = make_user()
    shared = DocumentChunk.objects.create(source_name="s", content="s", embedding=VEC)
    make_doc(owner)

    assert set(visible_chunks(AnonymousUser())) == {shared}


@pytest.mark.django_db
def test_retrieve_relevant_chunks_respects_owner():
    from chatbot.rag_helper import retrieve_relevant_chunks

    a, b = make_user(), make_user("b@example.com")
    make_doc(a, name="a.txt")
    make_doc(b, name="b.txt")

    with patch("chatbot.rag_helper.get_query_embedding", return_value=VEC):
        assert {r["source"] for r in retrieve_relevant_chunks("q", user=a)} == {"a.txt"}
        assert retrieve_relevant_chunks("q", user=None) == []
        assert retrieve_relevant_chunks("q") == []


@pytest.mark.django_db
def test_admin_ingest_keeps_user_chunks_and_replaces_shared(tmp_path):
    user = make_user()
    doc = make_doc(user, chunks=2)
    old = DocumentChunk.objects.create(source_name="old", content="old", embedding=VEC)
    (tmp_path / "new.txt").write_text("fresh " * 30, encoding="utf-8")

    ingest_documents(str(tmp_path), embed_content=lambda _c: VEC)

    assert doc.chunks.count() == 2
    assert not DocumentChunk.objects.filter(pk=old.pk).exists()
    assert DocumentChunk.objects.filter(document__isnull=True, source_name="new.txt").exists()


@pytest.mark.django_db
def test_chat_service_passes_user_to_retriever():
    from chatbot.services.chat import ChatService

    user = make_user()
    seen = {}

    def retriever(text, **kwargs):
        seen.update(kwargs)
        return []

    class Provider:
        def complete(self, **_kw):
            return "ok"

    ChatService.send_message(
        message="hi",
        session_id="s",
        provider_name="gemini",
        api_key="k",
        model=None,
        client_ip="1.1.1.1",
        user=user,
        _rate_limiter=lambda _k: True,
        _provider_factory=lambda _n: Provider(),
        _retriever=retriever,
    )

    assert seen["user"] == user


@pytest.mark.django_db
def test_chat_service_without_user_passes_none():
    from chatbot.services.chat import ChatService

    seen = {}

    def retriever(text, **kwargs):
        seen.update(kwargs)
        return []

    class Provider:
        def complete(self, **_kw):
            return "ok"

    ChatService.send_message(
        message="hi",
        session_id="s",
        provider_name="gemini",
        api_key="k",
        model=None,
        client_ip="1.1.1.1",
        _rate_limiter=lambda _k: True,
        _provider_factory=lambda _n: Provider(),
        _retriever=retriever,
    )

    assert seen["user"] is None


@pytest.mark.django_db
def test_no_missing_migrations():
    call_command("makemigrations", "--check", "--dry-run")
