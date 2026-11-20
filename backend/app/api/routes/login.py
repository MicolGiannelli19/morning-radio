from fastapi import APIRouter

from app.api.deps import UserStoreDep
from app.models import UserSummary

router = APIRouter(prefix="/login", tags=["login"])


@router.get("/users")
def list_login_users(users: UserStoreDep) -> list[UserSummary]:
    """Stub login: the users the frontend lets you sign in as.

    Removed when real auth lands; it exposes names only, never profiles.
    """
    return [UserSummary(id=u.id, name=u.name) for u in users.list_users()]
