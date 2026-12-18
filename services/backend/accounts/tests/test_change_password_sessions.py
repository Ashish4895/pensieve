"""Session revocation on password change."""

import threading

import pytest
from django.db import connection, transaction
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.token_blacklist.models import (
    BlacklistedToken,
    OutstandingToken,
)
from rest_framework_simplejwt.tokens import RefreshToken

from accounts.models import User
from accounts.services import AuthService
from accounts.tests.test_change_password import (  # noqa: F401
    NEW,
    OLD,
    URL,
    _post,
    clear_throttle_cache,
)

REFRESH_URL = "/api/v1/auth/refresh/"
EMAIL = "sessions@example.com"


def _sign_in(email=EMAIL):
    """Return a client holding its own session (cookies and access token)."""
    client = APIClient(enforce_csrf_checks=True)
    response = client.post(
        "/api/v1/auth/login/", {"email": email, "password": OLD}, format="json"
    )
    assert response.status_code == 200
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['data']['access']}")
    return client


def _refresh(client, token=None):
    """Call the refresh endpoint, optionally replaying a specific token."""
    if token is not None:
        client.cookies["refresh"] = token
    return client.post(
        REFRESH_URL,
        format="json",
        HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
    )


def _client_with_csrf(source):
    """A bearer-less client that reuses ``source``'s CSRF cookie."""
    client = APIClient(enforce_csrf_checks=True)
    client.cookies["csrftoken"] = source.cookies["csrftoken"].value
    return client


@pytest.fixture
def user(db):
    return User.objects.create_user(email=EMAIL, password=OLD)


@pytest.mark.django_db
def test_change_revokes_other_sessions_including_rotated_tokens(user):
    first = _sign_in()
    second = _sign_in()
    first_original = first.cookies["refresh"].value
    second_original = second.cookies["refresh"].value

    assert _refresh(second).status_code == 200
    second_rotated = second.cookies["refresh"].value
    assert second_rotated != second_original
    # Revocation can only find rotated tokens if rotation records them.
    jti = RefreshToken(second_rotated)["jti"]
    assert OutstandingToken.objects.filter(jti=jti, user=user).exists()

    response = _post(first)

    assert response.status_code == 200
    assert response.data["data"] is None
    for token in (second_original, second_rotated, first_original):
        assert _refresh(_client_with_csrf(second), token).status_code == 401
    assert first.cookies["refresh"].value != first_original
    assert _refresh(first).status_code == 200


@pytest.mark.django_db
def test_new_cookie_attributes(user):
    client = _sign_in()
    response = _post(client)
    cookie = response.cookies["refresh"]
    assert cookie["httponly"] is True
    assert cookie["samesite"] == "Lax"
    assert cookie["path"] == "/api/v1/auth/"
    assert int(cookie["max-age"]) == 7 * 24 * 60 * 60
    assert response.cookies["csrftoken"].value


@pytest.mark.django_db
def test_bearer_token_alone_is_enough(user):
    signed_in = _sign_in()
    client = APIClient(enforce_csrf_checks=True)
    client.credentials(**signed_in._credentials)

    assert _post(client).status_code == 200
    assert _refresh(client).status_code == 200


@pytest.mark.django_db
def test_other_users_sessions_are_untouched(user):
    User.objects.create_user(email="other@example.com", password=OLD)
    other = _sign_in("other@example.com")

    assert _post(_sign_in()).status_code == 200
    assert _refresh(other).status_code == 200


@pytest.mark.django_db
@pytest.mark.parametrize(
    "current,new",
    [("WrongPass123!", NEW), (OLD, OLD), (OLD, "123")],
)
def test_rejected_change_revokes_nothing(user, current, new):
    client = _sign_in()
    other = _sign_in()

    response = _post(client, current=current, new=new)

    assert response.status_code == 400
    assert not response.cookies
    assert not BlacklistedToken.objects.exists()
    assert _refresh(other).status_code == 200


@pytest.mark.django_db
def test_unauthenticated_and_throttled_attempts_revoke_nothing(user):
    client = _sign_in()

    anonymous = APIClient().post(
        URL, {"current_password": OLD, "new_password": NEW}, format="json"
    )
    assert anonymous.status_code == 401
    assert not anonymous.cookies

    for _ in range(5):
        _post(client, current="WrongPass123!")
    throttled = _post(client)
    assert throttled.status_code == 429
    assert not throttled.cookies
    assert not BlacklistedToken.objects.exists()


@pytest.mark.django_db
def test_failed_revocation_rolls_back_the_password(user, monkeypatch):
    client = _sign_in()

    def fail(_user):
        raise RuntimeError("boom")

    monkeypatch.setattr(AuthService, "_revoke_refresh_tokens", fail)
    response = _post(client)

    assert response.status_code == 500
    assert "refresh" not in response.cookies
    user.refresh_from_db()
    assert user.check_password(OLD)


@pytest.mark.django_db(transaction=True)
def test_refresh_racing_a_password_change_is_rejected():
    user = User.objects.create_user(email=EMAIL, password=OLD)
    token = AuthService.issue_tokens(user)["refresh"]
    outcome = []

    def rotate():
        try:
            outcome.append(AuthService.rotate_refresh_token(token))
        except TokenError as exc:
            outcome.append(exc)
        finally:
            connection.close()

    thread = threading.Thread(target=rotate)
    with transaction.atomic():
        AuthService.change_password(user, NEW)
        thread.start()
        thread.join(timeout=1)
        assert thread.is_alive(), "refresh must wait for the change to commit"
    thread.join(timeout=10)

    assert len(outcome) == 1
    assert isinstance(outcome[0], TokenError)


@pytest.mark.django_db
def test_change_based_on_a_stale_password_is_rejected(user):
    """The second of two concurrent changes must not overwrite the first."""
    first = User.objects.get(pk=user.pk)
    second = User.objects.get(pk=user.pk)
    tokens = AuthService.change_password(first, NEW)

    with pytest.raises(ValidationError):
        AuthService.change_password(second, "AnotherStrongPass789!")

    user.refresh_from_db()
    assert user.check_password(NEW)
    assert AuthService.rotate_refresh_token(tokens["refresh"])


@pytest.mark.django_db(transaction=True)
def test_login_racing_a_password_change_gets_no_session():
    """A login that verified the old password must not outlive the change."""
    user = User.objects.create_user(email=EMAIL, password=OLD)
    verified_before_change = User.objects.get(pk=user.pk)
    outcome = []

    def finish_login():
        try:
            outcome.append(AuthService.start_session(verified_before_change))
        except ValidationError as exc:
            outcome.append(exc)
        finally:
            connection.close()

    thread = threading.Thread(target=finish_login)
    with transaction.atomic():
        AuthService.change_password(user, NEW)
        thread.start()
        thread.join(timeout=1)
        assert thread.is_alive(), "login must wait for the change to commit"
    thread.join(timeout=10)

    assert len(outcome) == 1
    assert isinstance(outcome[0], ValidationError)
