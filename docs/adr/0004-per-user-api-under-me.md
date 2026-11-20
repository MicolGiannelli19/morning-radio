# 0004: Every user route lives under `/me`, and access control is one dependency

**Status:** Accepted, 18 Nov 2026

## Context

Users read their own briefings and edit their own profile. Nothing in the requirements lets one user see another's data, and there is no admin screen. The obvious REST shape, `/users/{user_id}/briefings`, puts the user id in the URL, so every route has to check that the caller *is* that user, and one forgotten check leaks another user's briefings.

Login is a stub for now (an `X-User-Id` header), and real auth comes later. Swapping it must not touch every route.

## Decision

- Every route that touches a user's data sits under **`/me`**. No route takes a user id from the URL or the body. The user always comes from the `CurrentUser` dependency (`get_current_user` in `backend/app/api/deps.py`).
- `get_current_user` is the **only** place access control lives. Today it reads `X-User-Id`, declared as an OpenAPI security scheme, and answers 401 for an unknown or missing user. Real auth replaces this one function.
- Stores take `user_id` as an argument, so a lookup is always scoped to the caller. Asking for another user's briefing id gives 404, not 403, so ids reveal nothing.
- Routes outside `/me` are public and hold no user data: `GET /health`, and `GET /login/users` for the stub login (removed with real auth).

## Consequences

- One user can't reach another's data unless `get_current_user` itself is wrong. `tests/test_openapi.py` checks that every `/me` operation declares the security scheme and its 401, and `tests/api/routes/test_me.py` checks cross-user access.
- Admin or support views (one person reading many users' data) need a separate router with its own authorisation. That will be a deliberate addition, not a parameter on these routes.
- Until real auth lands, anyone can act as any user by naming them. The backend must not be exposed beyond a local demo.
