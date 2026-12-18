# Password change kept existing sessions

## What happened

The first version of `POST /api/v1/auth/change-password/` updated the password
but every existing refresh token kept working. A test recorded this as known
behavior instead of treating it as a defect.

## Root cause

JWTs are not tied to the password. Django ends session-cookie logins when the
password hash changes, but simplejwt does not do that unless asked to.

## Rule going forward

- Any change to a credential or to account access (password, email, role,
  deactivation) must state what happens to existing sessions, and test it.
- Test revocation with two clients, including a refresh token that has already
  been rotated.
- A blacklist check followed by issuing a token is not atomic by itself. Lock the
  user row in both the issuing and the revoking path.
