# A missing user meant "every user"

## What happened

Routes without sign-in could read and clear messages belonging to signed-in users.

## Root cause

The owner filter was applied only when a user was passed, so leaving it out
widened the query instead of narrowing it.

## Rule going forward

- A missing identity must narrow access, never skip the owner filter.
- Test each unauthenticated route against data owned by a signed-in user.
