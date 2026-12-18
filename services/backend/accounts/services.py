import logging

from django.db import transaction
from rest_framework.exceptions import ValidationError
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.token_blacklist.models import (
    BlacklistedToken,
    OutstandingToken,
)
from rest_framework_simplejwt.tokens import RefreshToken

from accounts.models import User

logger = logging.getLogger(__name__)


class AuthService:
    @staticmethod
    def register(email, password):
        return User.objects.create_user(email=email, password=password)

    @staticmethod
    def issue_tokens(user):
        refresh = RefreshToken.for_user(user)
        return {"access": str(refresh.access_token), "refresh": str(refresh)}

    @staticmethod
    def start_session(user):
        """Issue tokens for a user whose credentials were just verified.

        Holds the same per-user lock as ``change_password``, so a login that
        checked the old password cannot receive a session after the change.

        Raises ``ValidationError`` if the password changed after ``user`` was
        loaded.
        """
        with transaction.atomic():
            locked = AuthService._lock_user(user.pk)
            if locked is None or locked.password != user.password:
                raise ValidationError(
                    {"non_field_errors": ["Invalid email or password."]}
                )
            return AuthService.issue_tokens(user)

    @staticmethod
    def rotate_refresh_token(raw_token):
        """Exchange a refresh token for a new access and refresh pair.

        Rotation holds the same per-user lock as ``change_password``. Without
        it, a refresh running alongside a password change could pass the
        blacklist check before the revocation commits and then mint a token
        that outlives it.

        Raises ``TokenError`` if the token is invalid, expired or revoked.
        """
        # Verify before locking so that only a genuine token can take the lock.
        user_id = RefreshToken(raw_token).get(api_settings.USER_ID_CLAIM)
        with transaction.atomic():
            AuthService._lock_user(user_id)
            # The serializer re-checks the blacklist now that the lock is held.
            serializer = TokenRefreshSerializer(data={"refresh": raw_token})
            serializer.is_valid(raise_exception=True)
        return serializer.validated_data

    @staticmethod
    def change_password(user, new_password):
        """Set a new password, revoke every session and start a fresh one.

        All of ``user``'s outstanding refresh tokens are blacklisted in the same
        transaction as the password update. Access tokens already issued stay
        valid until they expire. Returns the new token pair for the caller.
        Never logs secrets.

        Raises ``ValidationError`` if the password changed after ``user`` was
        loaded, because the current password was checked against the old hash.
        """
        with transaction.atomic():
            locked = AuthService._lock_user(user.pk)
            if locked is None or locked.password != user.password:
                raise ValidationError(
                    {"non_field_errors": ["Current password is incorrect."]}
                )
            user.set_password(new_password)
            user.save(update_fields=["password"])
            revoked = AuthService._revoke_refresh_tokens(user)
            # Issued after the revocation so that this token survives it.
            tokens = AuthService.issue_tokens(user)
        logger.info(
            "auth.password_changed",
            extra={
                "event": "auth.password_changed",
                "user_id": user.pk,
                "revoked_tokens": revoked,
            },
        )
        return tokens

    @staticmethod
    def _lock_user(user_id):
        """Row-lock the user until the transaction ends; return the fresh row."""
        # no_key leaves inserts that reference the user (e.g. login) unblocked.
        return User.objects.select_for_update(no_key=True).filter(pk=user_id).first()

    @staticmethod
    def _revoke_refresh_tokens(user):
        """Blacklist the user's outstanding refresh tokens; return the count."""
        pending = OutstandingToken.objects.filter(
            user=user, blacklistedtoken__isnull=True
        )
        # ignore_conflicts: a concurrent logout may blacklist one of these first.
        return len(
            BlacklistedToken.objects.bulk_create(
                [BlacklistedToken(token=token) for token in pending],
                ignore_conflicts=True,
            )
        )
