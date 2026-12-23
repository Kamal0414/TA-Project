from datetime import date, datetime, time
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from . import models as m


def _tz(v):
    try:
        ZoneInfo(v)
    except Exception:
        raise ValueError("unknown timezone")
    return v


TZ = Annotated[str, AfterValidator(_tz)]
Name = Annotated[str, Field(min_length=1, max_length=100)]
Email = Annotated[str, Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=150)]
Level = Annotated[int, Field(ge=1, le=4)]
Cap = Annotated[int, Field(ge=1, le=40)]


class Login(BaseModel):
    user_id: int
    access_code: str = ""


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    email: str
    role: m.Role
    timezone: str
    is_active: bool


class Ref(BaseModel):
    id: int
    name: str


class InterviewOut(BaseModel):
    id: int
    status: m.Status
    start: datetime
    end: datetime
    candidate: Ref
    panelist: Ref
    recruiter: Ref
    round_id: int
    round_name: str
    category: m.Category
    job_title: str
    skill: str
    has_feedback: bool
    cancel_reason: str | None
    requested_at: datetime
    responded_at: datetime | None


class SlotOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    start: datetime
    end: datetime
    panelist_id: int
    panelist_name: str
    utilization: float
    daily_remaining: int
    weekly_remaining: int


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    kind: str
    message: str
    interview_id: int | None
    is_read: bool
    created_at: datetime


class Book(BaseModel):
    candidate_id: int
    round_id: int
    panelist_id: int
    start: AwareDatetime


class Reschedule(BaseModel):
    start: AwareDatetime
    panelist_id: int | None = None


class Cancel(BaseModel):
    reason: str = Field(min_length=3, max_length=200)


class Respond(BaseModel):
    action: Literal["accept", "reject"]


class FeedbackIn(BaseModel):
    recommendation: m.Recommendation
    rating: int = Field(ge=1, le=5)
    comments: str = Field(min_length=1, max_length=2000)


class Window(BaseModel):
    weekday: int = Field(ge=0, le=6)
    start_time: time
    end_time: time

    @model_validator(mode="after")
    def order(self):
        if self.end_time <= self.start_time or self.start_time.tzinfo or self.end_time.tzinfo:
            raise ValueError("need local times with end after start")
        return self


class Block(BaseModel):
    start: AwareDatetime
    end: AwareDatetime
    reason: str = Field("", max_length=200)

    @model_validator(mode="after")
    def order(self):
        if self.end <= self.start:
            raise ValueError("end must be after start")
        return self


class Capacity(BaseModel):
    daily_cap: Cap
    weekly_cap: Cap


class UserIn(BaseModel):
    name: Name
    email: Email
    role: m.Role
    timezone: TZ = "UTC"
    is_active: bool = True


class PanelistIn(Capacity):
    max_level: Level
    timezone: TZ
    skill_ids: list[int]


class SkillIn(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=80)]
    technology: Annotated[str, Field(min_length=1, max_length=80)]


class PanelIn(BaseModel):
    name: Name
    member_ids: list[int] = []


class RulesIn(BaseModel):
    buffer_minutes: int = Field(ge=0, le=240)
    slot_step_minutes: Literal[15, 30, 60]
    sla_hours: int = Field(ge=1, le=720)
    business_timezone: TZ


class HolidayIn(BaseModel):
    day: date
    name: Name


class CandidateIn(BaseModel):
    name: Name
    email: Email


class RoundIn(BaseModel):
    name: Name
    skill_id: int
    level: Level
    duration_minutes: int = Field(60, ge=15, le=240)
    category: m.Category = m.Category.TECHNICAL


class RequisitionIn(BaseModel):
    code: Annotated[str, Field(min_length=1, max_length=20)]
    title: Annotated[str, Field(min_length=1, max_length=150)]
    is_open: bool = True


class Reset(BaseModel):
    confirm: Literal["RESET"]
