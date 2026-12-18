import logging

import pytest

from accounts.tests.test_change_password import (  # noqa: F401
    NEW,
    OLD,
    _login_client,
    _post,
    clear_throttle_cache,
)


@pytest.mark.django_db
def test_multiple_weak_messages_are_joined_in_message():
    client, _ = _login_client()
    response = _post(client, new="123")
    assert response.status_code == 400
    assert len(response.data["errors"]["non_field_errors"]) >= 2
    for part in response.data["errors"]["non_field_errors"]:
        assert part in response.data["message"]


@pytest.mark.django_db
def test_whitespace_only_new_password_rejected():
    client, user = _login_client()
    response = _post(client, new="        ")
    assert response.status_code == 400
    assert response.data["success"] is False
    user.refresh_from_db()
    assert user.check_password(OLD)


@pytest.mark.django_db
def test_null_current_password_is_field_error():
    client, _ = _login_client()
    response = _post(client, current=None)
    assert response.status_code == 400
    assert "current_password" in response.data["errors"]


@pytest.mark.django_db
def test_case_variant_is_allowed():
    client, user = _login_client()
    response = _post(client, new=OLD.swapcase())
    assert response.status_code == 200
    user.refresh_from_db()
    assert user.check_password(OLD.swapcase())


@pytest.mark.django_db
def test_unicode_and_long_password():
    client, user = _login_client()
    new = "Pässwörd-密码-🔐-" + "x" * 500
    assert _post(client, new=new).status_code == 200
    user.refresh_from_db()
    assert user.check_password(new)


@pytest.mark.django_db
def test_old_access_token_still_works_after_change():
    """Accepted: access tokens are stateless and last until they expire."""
    client, _ = _login_client()
    assert _post(client).status_code == 200
    assert client.get("/api/v1/auth/me/").status_code == 200


@pytest.mark.django_db
def test_success_log_has_user_id_and_no_passwords(caplog):
    client, user = _login_client()
    with caplog.at_level(logging.DEBUG):
        assert _post(client).status_code == 200
    records = [r for r in caplog.records if r.getMessage() == "auth.password_changed"]
    assert len(records) == 1
    assert records[0].user_id == user.pk
    assert OLD not in caplog.text and NEW not in caplog.text


@pytest.mark.django_db
def test_failed_attempt_does_not_log_passwords(caplog):
    client, _ = _login_client()
    with caplog.at_level(logging.DEBUG):
        _post(client, current="WrongPass123!")
    assert "WrongPass123!" not in caplog.text and NEW not in caplog.text
    assert not [r for r in caplog.records if r.getMessage() == "auth.password_changed"]


@pytest.mark.django_db
def test_throttle_scope_is_per_user():
    a, _ = _login_client(email="a@example.com")
    b, _ = _login_client(email="b@example.com")
    for _ in range(5):
        _post(a, current="WrongPass123!")
    assert _post(a, current="WrongPass123!").status_code == 429
    assert _post(b).status_code == 200
