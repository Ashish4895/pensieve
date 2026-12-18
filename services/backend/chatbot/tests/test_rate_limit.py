"""The chat limit is counted per account and kept in the shared cache."""

from types import SimpleNamespace
from unittest.mock import patch

import pytest

from chatbot.rate_limit import allow, client_key


@pytest.fixture(autouse=True)
def limit_of_two(settings):
    settings.CHAT_RATE_LIMIT = 2


def test_accounts_behind_one_address_are_counted_separately():
    first = client_key(SimpleNamespace(pk=1), "10.0.0.1")
    second = client_key(SimpleNamespace(pk=2), "10.0.0.1")

    assert [allow(first), allow(first), allow(first)] == [True, True, False]
    assert allow(second)


def test_changing_address_does_not_reset_an_account():
    user = SimpleNamespace(pk=1)
    allow(client_key(user, "10.0.0.1"))
    allow(client_key(user, "10.0.0.2"))

    assert not allow(client_key(user, "10.0.0.3"))


def test_signed_out_callers_are_counted_by_address():
    assert client_key(None, "10.0.0.1") == "ip:10.0.0.1"


def test_limit_resets_in_the_next_window():
    with patch("chatbot.rate_limit.time.time", return_value=7200.0):
        assert [allow("k"), allow("k"), allow("k")] == [True, True, False]
    with patch("chatbot.rate_limit.time.time", return_value=10800.0):
        assert allow("k")
