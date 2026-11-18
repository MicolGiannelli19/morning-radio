from typing import Annotated

from fastapi import Depends, Header, HTTPException, status

from app.core.config import settings
from app.models import User
from app.store import BriefingStore, FileBriefingStore, FileUserStore, UserStore


def get_user_store() -> UserStore:
    return FileUserStore(settings.DATA_DIR / "users.json")


def get_briefing_store() -> BriefingStore:
    return FileBriefingStore(settings.DATA_DIR / "briefings")


UserStoreDep = Annotated[UserStore, Depends(get_user_store)]
BriefingStoreDep = Annotated[BriefingStore, Depends(get_briefing_store)]


def get_current_user(
    users: UserStoreDep,
    x_user_id: Annotated[str | None, Header()] = None,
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
