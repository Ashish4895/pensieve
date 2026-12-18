import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from accounts.models import User

URL = "/api/v1/auth/change-password/"
OLD = "OldStrongPass123!"
NEW = "NewStrongPass456!"


@pytest.fixture(autouse=True)
def clear_throttle_cache(settings):
    # In-process cache keeps throttle state hermetic (no Redis needed in tests).
    settings.CACHES = {
        "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}
    }
    cache.clear()
    yield
    cache.clear()


def _login_client(role=User.Role.USER, email="cp@example.com"):
    user = User.objects.create_user(email=email, password=OLD, role=role)
    client = APIClient()
    login = client.post(
        "/api/v1/auth/login/", {"email": email, "password": OLD}, format="json"
    )
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['data']['access']}")
    return client, user


def _post(client, current=OLD, new=NEW):
    return client.post(
        URL, {"current_password": current, "new_password": new}, format="json"
    )


@pytest.mark.django_db
def test_success_envelope_and_password_swap():
    client, user = _login_client()
    response = _post(client)
    assert response.status_code == 200
    assert response.data == {
        "success": True,
        "message": "Password changed",
        "data": None,
        "errors": None,
    }
    user.refresh_from_db()
    assert not user.check_password(OLD)
    assert user.check_password(NEW)
    anon = APIClient()
    assert (
        anon.post(
            "/api/v1/auth/login/", {"email": user.email, "password": OLD}, format="json"
        ).status_code
        == 400
    )
    assert (
        anon.post(
            "/api/v1/auth/login/", {"email": user.email, "password": NEW}, format="json"
        ).status_code
        == 200
    )


@pytest.mark.django_db
@pytest.mark.parametrize("role", [User.Role.USER, User.Role.ADMIN, User.Role.SUPER_ADMIN])
def test_each_role_can_change_own_password(role):
    client, user = _login_client(role=role, email=f"{role}@example.com")
    assert _post(client).status_code == 200
    user.refresh_from_db()
    assert user.check_password(NEW)


@pytest.mark.django_db
def test_wrong_current_password():
    client, user = _login_client()
    response = _post(client, current="WrongPass123!")
    assert response.status_code == 400
    assert response.data["success"] is False
    assert response.data["message"] == "Current password is incorrect."
    user.refresh_from_db()
    assert user.check_password(OLD)


@pytest.mark.django_db
def test_same_as_current():
    client, _ = _login_client()
    response = _post(client, new=OLD)
    assert response.status_code == 400
    assert (
        response.data["message"]
        == "New password must be different from the current password."
    )


@pytest.mark.django_db
def test_weak_new_password():
    client, user = _login_client()
    response = _post(client, new="123")
    assert response.status_code == 400
    assert response.data["success"] is False
    assert response.data["message"]
    user.refresh_from_db()
    assert user.check_password(OLD)


@pytest.mark.django_db
def test_missing_fields_returns_400():
    client, _ = _login_client()
    response = client.post(URL, {}, format="json")
    assert response.status_code == 400
    assert response.data["success"] is False


@pytest.mark.django_db
def test_unauthenticated_returns_401():
    response = _post(APIClient())
    assert response.status_code == 401
    assert response.data["success"] is False


@pytest.mark.django_db
def test_throttled_after_five_attempts():
    client, _ = _login_client()
    for _ in range(5):
        assert _post(client, current="WrongPass123!").status_code == 400
    response = _post(client, current="WrongPass123!")
    assert response.status_code == 429
    assert response.data["success"] is False
