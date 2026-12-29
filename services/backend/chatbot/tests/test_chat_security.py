"""Key handling and rate limiting on the chat API, and the removed old routes."""

import os
from unittest.mock import MagicMock, patch

import pytest
from django.urls import Resolver404, resolve
from rest_framework.test import APIClient

from accounts.models import User
from chatbot.models import Message
from chatbot.rag_helper import get_query_embedding


@pytest.fixture
def client(db):
    client = APIClient()
    client.force_authenticate(
        user=User.objects.create_user(email="c@example.com", password="StrongPass123!")
    )
    return client


def send(client, **headers):
    return client.post(
        "/api/v1/chat/",
        {"message": "hi", "session_id": "t"},
        format="json",
        **headers,
    )


@patch("chatbot.services.chat.retrieve_relevant_chunks", return_value=[])
@patch("chatbot.services.chat.get_provider")
def test_provider_key_is_used_but_never_stored(get_provider, _retrieve, client):
    provider = get_provider.return_value
    provider.complete.return_value = "answer"
    provider.complete_with_tools.return_value = "answer"

    response = send(client, HTTP_X_API_KEY="sk-test", HTTP_X_PROVIDER="openai")

    assert response.status_code == 200
    call = provider.complete.call_args or provider.complete_with_tools.call_args
    assert call.kwargs["api_key"] == "sk-test"
    rows = list(Message.objects.filter(session_id="t"))
    assert len(rows) == 2
    assert all("sk-test" not in row.content for row in rows)


@patch("chatbot.services.chat.retrieve_relevant_chunks", return_value=[])
@patch("chatbot.services.chat.get_provider")
def test_limit_applies_and_requests_without_a_key_do_not_count(
    get_provider, _retrieve, client, settings
):
    settings.CHAT_RATE_LIMIT = 2
    get_provider.return_value.complete.return_value = "ok"
    get_provider.return_value.complete_with_tools.return_value = "ok"

    for _ in range(3):
        assert send(client).status_code == 401
    statuses = [send(client, HTTP_X_API_KEY="sk-test").status_code for _ in range(3)]

    assert statuses == [200, 200, 429]


@pytest.mark.parametrize("path", ["/api/chat/", "/api/history/", "/api/clear/"])
def test_old_routes_are_not_api_views(path):
    """Nothing but the web app catch-all may answer these any more."""
    try:
        match = resolve(path)
    except Resolver404:
        return
    assert match.url_name == "spa"


def test_query_embedding_uses_server_gemini_key():
    response = MagicMock()
    response.embeddings[0].values = [0.1, 0.2]
    with (
        patch.dict(os.environ, {"GEMINI_API_KEY": "server-key"}),
        patch("chatbot.rag_helper.genai.Client") as client,
    ):
        client.return_value.models.embed_content.return_value = response
        assert get_query_embedding("query") == [0.1, 0.2]

    client.assert_called_once_with(api_key="server-key")
