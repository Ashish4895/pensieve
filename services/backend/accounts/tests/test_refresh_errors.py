"""Error responses of the refresh endpoint."""

from datetime import timedelta

import pytest
from rest_framework.test import APIClient
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from accounts.models import User
from accounts.services import AuthService
from accounts.tests.test_change_password import (  # noqa: F401
    OLD,
    _post,
    clear_throttle_cache,
)

REFRESH_URL = "/api/v1/auth/refresh/"
CSRF = "a" * 32


@pytest.fixture
def user(db):
    return User.objects.create_user(email="refresh@example.com", password=OLD)


def _refresh(token, header=CSRF):
    """POST to refresh with CSRF enforced; ``token=None`` sends no cookie."""
    client = APIClient(enforce_csrf_checks=True)
    client.cookies["csrftoken"] = CSRF
    if token is not None:
        client.cookies["refresh"] = token
    headers = {"HTTP_X_CSRFTOKEN": header} if header else {}
    return client.post(REFRESH_URL, format="json", **headers)


def _assert_rejected(response, status=401):
    assert response.status_code == status
    assert response.data["success"] is False
    assert "refresh" not in response.cookies


@pytest.mark.django_db
def test_missing_cookie(user):
    _assert_rejected(_refresh(None))


@pytest.mark.django_db
def test_invalid_token(user):
    _assert_rejected(_refresh("not-a-token"))


@pytest.mark.django_db
def test_expired_token(user):
    token = RefreshToken.for_user(user)
    token.set_exp(lifetime=-timedelta(seconds=1))
    _assert_rejected(_refresh(str(token)))


@pytest.mark.django_db
def test_reused_token(user):
    token = AuthService.issue_tokens(user)["refresh"]
    assert _refresh(token).status_code == 200
    _assert_rejected(_refresh(token))


@pytest.mark.django_db
@pytest.mark.parametrize("header", [None, "b" * 32])
def test_csrf_failure_does_not_rotate(user, header):
    token = AuthService.issue_tokens(user)["refresh"]
    _assert_rejected(_refresh(token, header=header), status=403)
    assert not BlacklistedToken.objects.exists()


@pytest.mark.django_db
def test_inactive_user_does_not_rotate(user):
    token = AuthService.issue_tokens(user)["refresh"]
    user.is_active = False
    user.save(update_fields=["is_active"])
    _assert_rejected(_refresh(token))
    assert not BlacklistedToken.objects.exists()


@pytest.mark.django_db
def test_expired_access_token_cannot_change_password(user):
    access = AccessToken.for_user(user)
    access.set_exp(lifetime=-timedelta(seconds=1))
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")

    response = _post(client)

    assert response.status_code == 401
    assert not response.cookies
    user.refresh_from_db()
    assert user.check_password(OLD)
    assert not BlacklistedToken.objects.exists()
