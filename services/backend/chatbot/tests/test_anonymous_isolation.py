"""A service call without a user must never reach a signed-in user's messages."""

from unittest.mock import patch

import pytest

from accounts.models import User
from chatbot.models import Message
from chatbot.services.chat import ChatService

SESSION = "shared-session-id"


@pytest.fixture
def messages(db):
    """One owned and one ownerless message under the same session ID."""
    user = User.objects.create_user(email="owner@example.com", password="OwnerPass123!")
    Message.objects.create(session_id=SESSION, user=user, role="user", content="private")
    Message.objects.create(session_id=SESSION, role="user", content="anonymous")
    return user


def test_history_without_a_user_excludes_owned_messages(messages):
    assert ChatService.get_history(SESSION) == [
        {"role": "user", "content": "anonymous"}
    ]


def test_clear_without_a_user_keeps_owned_messages(messages):
    ChatService.clear_history(SESSION)

    assert list(Message.objects.values_list("content", flat=True)) == ["private"]


@patch("chatbot.services.chat.retrieve_relevant_chunks", return_value=[])
@patch("chatbot.services.chat.get_provider")
def test_send_without_a_user_does_not_send_owned_messages_to_the_model(
    get_provider, _retrieve, messages
):
    provider = get_provider.return_value
    provider.complete.return_value = "answer"

    ChatService.send_message(
        message="hi",
        session_id=SESSION,
        provider_name="gemini",
        api_key="test-key",
        model=None,
        client_ip="192.0.2.40",
    )

    sent = [m.content for m in provider.complete.call_args.kwargs["messages"]]
    assert sent == ["anonymous", "hi"]
