from datetime import date
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints, field_validator

# The frontend copies these caps (frontend/src/components.tsx); a test in
# tests/test_openapi.py fails if the two drift apart.
MAX_INTERESTS = 20
MAX_PROFILE_TEXT = 80

# Trimmed, non-empty and short: these strings are embedded and sent to the LLM.
ProfileText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_PROFILE_TEXT),
]


class Profile(BaseModel):
    """What a user's briefings are personalised from."""

    position: str
    interests: list[str]
    location: str


class ProfileUpdate(BaseModel):
    """The profile a user saves from the profile page.

    Every field is trimmed and must be non-empty, though the interest list
    itself may be empty. Repeated interests (ignoring case) are dropped,
    keeping the first spelling. The caps keep one profile from fanning out
    into an unbounded number of retrievals.
    """

    position: ProfileText
    location: ProfileText
    interests: list[ProfileText] = Field(max_length=MAX_INTERESTS)

    @field_validator("interests")
    @classmethod
    def drop_repeats(cls, interests: list[str]) -> list[str]:
        seen: set[str] = set()
        unique = []
        for interest in interests:
            if interest.casefold() not in seen:
                seen.add(interest.casefold())
                unique.append(interest)
        return unique

    def to_profile(self) -> Profile:
        return Profile(**self.model_dump())


class User(BaseModel):
    """Someone who reads their own briefings. Stored; returned by `GET /me`."""

    id: str = Field(description="Stable, URL-safe id; the stub login sends it.")
    name: str = Field(description="Display name.")
    profile: Profile


class UserSummary(BaseModel):
    """Just enough to pick a user on the stub login screen."""

    id: str
    name: str


class BriefingSummary(BaseModel):
    """A briefing without its body, for listing past briefings."""

    id: str = Field(
        description="Unique per user. The date (YYYY-MM-DD) for now, so one a day."
    )
    # Annotated, not `= Field(...)`: a class attribute named `date` would
    # shadow the type once annotations are evaluated.
    date: Annotated[date, Field(description="The as-of date it was written for.")]
    headline: str = Field(description="The first level-1 heading of the Markdown.")


class Briefing(BriefingSummary):
    """One user's briefing. Stored; the body is Markdown that cites its sources."""

    markdown: str = Field(description="Untrusted: render it without raw HTML.")


class ErrorResponse(BaseModel):
    """The body of every 4xx error FastAPI raises (`HTTPException`)."""

    detail: str
