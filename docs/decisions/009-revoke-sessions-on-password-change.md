# ADR 009: Revoke refresh tokens on password change

- **Status:** Accepted
- **Date:** 2026-12-18

## Context

Changing a password updated the stored hash but left every issued refresh token
usable for up to seven days, so a password change could not remove someone who
already had a session. Refresh tokens rotate and the simplejwt blacklist app is
installed, which records each issued token per user.

## Decision

1. A password change blacklists all of the user's outstanding refresh tokens and
   issues one new token to the caller, in the same database transaction as the
   password update.
2. Password change and refresh rotation take the same row lock on the user, so a
   rotation running at the same time cannot produce a token that escapes the
   revocation.
3. Access tokens are left alone and expire after 15 minutes.
4. The endpoint is authorised by the Bearer access token only, so it needs no
   CSRF check. It sends a CSRF token with the new cookie, as login does.

Rejected alternative: simplejwt `CHECK_REVOKE_TOKEN`. It puts a hash of the
password hash into each token and compares it on use, which would also cut off
access tokens at once. Tokens issued before the setting is enabled lack that
claim, so turning it on would log out every existing user on deploy. It would
also need its own check in the WebSocket authentication, which validates tokens
without it.

## Consequences

- Other devices are signed out at their next refresh. For up to 15 minutes their
  access token still works on the API, SSE and WebSocket.
- Revocation depends on every refresh token being recorded as outstanding.
  simplejwt 5.5.1, the minimum this project allows, records rotated tokens; a
  test guards this.
- Login takes the same lock and re-checks the stored hash before issuing tokens,
  so a login that verified the old password during a change is rejected.
- Only this endpoint revokes sessions. Passwords changed through Django admin,
  a management command or `python run.py setup` do not.
- Refresh requests for one user are now serialised. If the same refresh token is
  sent twice at once, one request succeeds and the other gets 401.
- Of two password changes made at once, only the first succeeds.
