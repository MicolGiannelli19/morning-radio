from fastapi import APIRouter, HTTPException, status

from app.api.deps import UNAUTHORIZED, BriefingStoreDep, CurrentUser, UserStoreDep
from app.models import Briefing, BriefingSummary, ErrorResponse, ProfileUpdate, User

# Every route here depends on `CurrentUser`, so every one can answer 401.
router = APIRouter(prefix="/me", tags=["me"], responses=UNAUTHORIZED)

NOT_FOUND: dict[int | str, dict[str, object]] = {
    status.HTTP_404_NOT_FOUND: {"model": ErrorResponse, "description": "Not found"}
}


@router.get("")
def read_me(user: CurrentUser) -> User:
    """The current user and their profile."""
    return user


@router.put("/profile", responses=NOT_FOUND)
def update_my_profile(
    update: ProfileUpdate, user: CurrentUser, users: UserStoreDep
) -> User:
    """Replace the current user's profile. New briefings use it."""
    updated = users.update_profile(user.id, update.to_profile())
    if updated is None:  # the user was removed between auth and the write
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="User not found")
    return updated


@router.get("/briefings")
def list_my_briefings(
    user: CurrentUser, briefings: BriefingStoreDep
) -> list[BriefingSummary]:
    """The current user's briefings, newest first."""
    return briefings.list_briefings(user.id)


@router.get("/briefings/latest", responses=NOT_FOUND)
def read_my_latest_briefing(user: CurrentUser, briefings: BriefingStoreDep) -> Briefing:
    """The current user's newest briefing, as Markdown."""
    summaries = briefings.list_briefings(user.id)
    briefing = briefings.get_briefing(user.id, summaries[0].id) if summaries else None
    if briefing is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="No briefings yet")
    return briefing


@router.get("/briefings/{briefing_id}", responses=NOT_FOUND)
def read_my_briefing(
    briefing_id: str, user: CurrentUser, briefings: BriefingStoreDep
) -> Briefing:
    """One of the current user's briefings, as Markdown."""
    briefing = briefings.get_briefing(user.id, briefing_id)
    if briefing is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Briefing not found")
    return briefing
