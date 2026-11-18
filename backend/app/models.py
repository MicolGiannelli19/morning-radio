from datetime import date
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints, field_validator

MAX_INTERESTS = 20

Interest = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)
]


class Profile(BaseModel):
    """What a user's briefings are personalised from."""

    position: str
    interests: list[str]
    location: str


class InterestsUpdate(BaseModel):
    """The new interest list a user saves from the profile page.

    Interests are trimmed, and repeats (ignoring case) are dropped, keeping the
    first spelling. The caps keep one profile from fanning out into an
    unbounded number of retrievals.
    """

    interests: list[Interest] = Field(max_length=MAX_INTERESTS)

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


class User(BaseModel):
    id: str
    name: str
    profile: Profile


class UserSummary(BaseModel):
    """Just enough to pick a user on the stub login screen."""

    id: str
    name: str


class BriefingSummary(BaseModel):
    id: str
    date: date
    headline: str


class Briefing(BriefingSummary):
    markdown: str
