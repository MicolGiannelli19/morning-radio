from datetime import date

from pydantic import BaseModel


class Profile(BaseModel):
    """What a user's briefings are personalised from."""

    position: str
    interests: list[str]
    location: str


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
