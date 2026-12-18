"""Callers who are not signed in must never reach a signed-in user's messages."""

import json
from unittest.mock import patch

import pytest
from django.test import Client

from accounts.models import User
from chatbot.models import Message

SESSION = "shared-session-id"


@pytest.fixture
def messages(db):
    """One owned and one ownerless message under the same session ID."""
    user = User.objects.create_user(email="owner@example.com", password="OwnerPass123!")
    Message.objects.create(session_id=SESSION, user=user, role="user", content="private")
    Message.objects.create(session_id=SESSION, role="user", content="anonymous")
    return user


def test_anonymous_history_excludes_owned_messages(messages):
    response = Client().get("/api/history/", {"session_id": SESSION})

    assert response.json() == {"history": [{"role": "user", "content": "anonymous"}]}


def test_anonymous_clear_keeps_owned_messages(messages):
    response = Client().post(
        "/api/clear/",
        data=json.dumps({"session_id": SESSION}),
        content_type="application/json",
    )

    assert response.status_code == 200
    assert list(Message.objects.values_list("content", flat=True)) == ["private"]


@patch("chatbot.views.retrieve_relevant_chunks", return_value=[])
@patch("chatbot.views.get_provider")
def test_anonymous_chat_does_not_send_owned_messages_to_the_model(
    get_provider, _retrieve, messages
):
    provider = get_provider.return_value
    provider.complete.return_value = "answer"

    response = Client().post(
        "/api/chat/",
        data=json.dumps({"message": "hi", "session_id": SESSION}),
        content_type="application/json",
        HTTP_X_API_KEY="test-key",
        REMOTE_ADDR="192.0.2.40",
    )

    assert response.status_code == 200
    sent = [m.content for m in provider.complete.call_args.kwargs["messages"]]
    assert sent == ["anonymous", "hi"]
