from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import APIKeyHeader

from app.core.config import settings
from app.models import ErrorResponse, User
from app.store import BriefingStore, FileBriefingStore, FileUserStore, UserStore

# The production wiring: the one place that picks a store implementation.
# Tests swap these with `app.dependency_overrides`; the App DB replaces them.


def get_user_store() -> UserStore:
    return FileUserStore(settings.DATA_DIR / "users.json")


def get_briefing_store() -> BriefingStore:
    return FileBriefingStore(settings.DATA_DIR / "briefings")


UserStoreDep = Annotated[UserStore, Depends(get_user_store)]
BriefingStoreDep = Annotated[BriefingStore, Depends(get_briefing_store)]

# A security scheme (not a plain `Header`) so OpenAPI marks the routes as
# protected and /docs gets an "Authorize" button. `auto_error=False` lets us
# return 401 rather than FastAPI's default 403 when the header is missing.
user_id_header = APIKeyHeader(
    name="X-User-Id",
    auto_error=False,
    description="Stub login: the id of the user to act as.",
)

UNAUTHORIZED: dict[int | str, dict[str, object]] = {
    status.HTTP_401_UNAUTHORIZED: {
        "model": ErrorResponse,
        "description": "Unknown or missing user",
    }
}


def get_current_user(
    users: UserStoreDep,
    x_user_id: Annotated[str | None, Depends(user_id_header)],
) -> User:
    """Stub login: the user is whoever the `X-User-Id` header names.

    This is the one place access control lives. Real auth replaces this
    function; every `/me` route keeps working unchanged.
    """
    user = users.get_user(x_user_id) if x_user_id else None
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Unknown or missing user",
        )
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
