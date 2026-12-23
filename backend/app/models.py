import enum
from datetime import date, datetime, time, timezone

from sqlalchemy import (CheckConstraint, DateTime, Enum, ForeignKey, Index, String, Text,
                        TypeDecorator, UniqueConstraint)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def utcnow():
    return datetime.now(timezone.utc)


class UTCDateTime(TypeDecorator):
    """Accepts only aware datetimes; stores and returns UTC."""
    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("naive datetime not allowed")
        return value.astimezone(timezone.utc)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)


class Role(str, enum.Enum):
    RECRUITER = "recruiter"
    PANEL_MEMBER = "panel_member"
    TA_MANAGER = "ta_manager"
    ADMIN = "admin"


class Status(str, enum.Enum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    CANCELLED = "cancelled"
    COMPLETED = "completed"


class Category(str, enum.Enum):
    TECHNICAL = "technical"
    BEHAVIORAL = "behavioral"
    SYSTEM_DESIGN = "system_design"
    OTHER = "other"


class Recommendation(str, enum.Enum):
    STRONG_HIRE = "strong_hire"
    HIRE = "hire"
    HOLD = "hold"
    NO_HIRE = "no_hire"


LEVELS = {"Junior": 1, "Mid": 2, "Senior": 3, "Lead": 4}


def enum_col(cls):
    return Enum(cls, native_enum=False, create_constraint=True, length=20)


def fk(target, **kw):
    return mapped_column(ForeignKey(target, ondelete=kw.pop("ondelete", "RESTRICT")), **kw)


class Id:
    id: Mapped[int] = mapped_column(primary_key=True)


class User(Id, Base):
    __tablename__ = "users"
    name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(150), unique=True)
    role: Mapped[Role] = mapped_column(enum_col(Role), index=True)
    timezone: Mapped[str] = mapped_column(String(50), default="UTC")
    is_active: Mapped[bool] = mapped_column(default=True)
    profile: Mapped["PanelistProfile | None"] = relationship(back_populates="user")
    skills: Mapped[list["Skill"]] = relationship(secondary="panelist_skills")


class PanelistProfile(Base):
    __tablename__ = "panelist_profiles"
    __table_args__ = (CheckConstraint("daily_cap > 0 AND weekly_cap > 0"),
                      CheckConstraint("max_level BETWEEN 1 AND 4"))
    user_id: Mapped[int] = fk("users.id", primary_key=True, ondelete="CASCADE")
    max_level: Mapped[int]
    daily_cap: Mapped[int] = mapped_column(default=2)
    weekly_cap: Mapped[int] = mapped_column(default=6)
    user: Mapped[User] = relationship(back_populates="profile")


class Panel(Id, Base):
    __tablename__ = "panels"
    name: Mapped[str] = mapped_column(String(100), unique=True)
    members: Mapped[list[User]] = relationship(secondary="panel_memberships")


class PanelMembership(Base):
    __tablename__ = "panel_memberships"
    panel_id: Mapped[int] = fk("panels.id", primary_key=True, ondelete="CASCADE")
    user_id: Mapped[int] = fk("users.id", primary_key=True, ondelete="CASCADE")


class Skill(Id, Base):
    __tablename__ = "skills"
    name: Mapped[str] = mapped_column(String(80), unique=True)
    technology: Mapped[str] = mapped_column(String(80), index=True)


class PanelistSkill(Base):
    __tablename__ = "panelist_skills"
    user_id: Mapped[int] = fk("users.id", primary_key=True, ondelete="CASCADE")
    skill_id: Mapped[int] = fk("skills.id", primary_key=True, ondelete="CASCADE")


class Candidate(Id, Base):
    __tablename__ = "candidates"
    name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(150), unique=True)


class JobRequisition(Id, Base):
    __tablename__ = "job_requisitions"
    code: Mapped[str] = mapped_column(String(20), unique=True)
    title: Mapped[str] = mapped_column(String(150))
    recruiter_id: Mapped[int] = fk("users.id", index=True)
    is_open: Mapped[bool] = mapped_column(default=True)


class InterviewRound(Id, Base):
    __tablename__ = "interview_rounds"
    __table_args__ = (UniqueConstraint("requisition_id", "sequence"),
                      CheckConstraint("duration_minutes > 0"),
                      CheckConstraint("level BETWEEN 1 AND 4"))
    requisition_id: Mapped[int] = fk("job_requisitions.id", ondelete="CASCADE")
    sequence: Mapped[int]
    name: Mapped[str] = mapped_column(String(100))
    skill_id: Mapped[int] = fk("skills.id")
    level: Mapped[int]
    duration_minutes: Mapped[int] = mapped_column(default=60)
    category: Mapped[Category] = mapped_column(enum_col(Category), default=Category.TECHNICAL)


class Availability(Id, Base):
    """Weekly recurring window in the panelist's local time. weekday: 0 = Monday."""
    __tablename__ = "availability"
    __table_args__ = (CheckConstraint("weekday BETWEEN 0 AND 6"),
                      CheckConstraint("end_time > start_time"))
    panelist_id: Mapped[int] = fk("users.id", index=True, ondelete="CASCADE")
    weekday: Mapped[int]
    start_time: Mapped[time]
    end_time: Mapped[time]


class CalendarBlock(Id, Base):
    __tablename__ = "calendar_blocks"
    __table_args__ = (CheckConstraint("end_at > start_at"),
                      Index("ix_block_panelist_start", "panelist_id", "start_at"))
    panelist_id: Mapped[int] = fk("users.id", ondelete="CASCADE")
    start_at: Mapped[datetime] = mapped_column(UTCDateTime)
    end_at: Mapped[datetime] = mapped_column(UTCDateTime)
    reason: Mapped[str] = mapped_column(String(200), default="")


class Interview(Id, Base):
    __tablename__ = "interviews"
    __table_args__ = (CheckConstraint("end_at > start_at"),
                      Index("ix_interview_panelist_start", "panelist_id", "start_at"),
                      Index("ix_interview_candidate_start", "candidate_id", "start_at"))
    candidate_id: Mapped[int] = fk("candidates.id")
    round_id: Mapped[int] = fk("interview_rounds.id")
    panelist_id: Mapped[int] = fk("users.id")
    recruiter_id: Mapped[int] = fk("users.id", index=True)
    start_at: Mapped[datetime] = mapped_column(UTCDateTime)
    end_at: Mapped[datetime] = mapped_column(UTCDateTime)
    status: Mapped[Status] = mapped_column(enum_col(Status), default=Status.PENDING, index=True)
    requested_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    responded_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    cancel_reason: Mapped[str | None] = mapped_column(String(200))


class SchedulingRule(Id, Base):
    """Single row (id=1)."""
    __tablename__ = "scheduling_rules"
    __table_args__ = (CheckConstraint("buffer_minutes >= 0"), CheckConstraint("slot_step_minutes > 0"))
    buffer_minutes: Mapped[int] = mapped_column(default=30)
    slot_step_minutes: Mapped[int] = mapped_column(default=30)
    sla_hours: Mapped[int] = mapped_column(default=48)
    business_timezone: Mapped[str] = mapped_column(String(50), default="UTC")


class BusinessHoliday(Id, Base):
    __tablename__ = "business_holidays"
    day: Mapped[date] = mapped_column(unique=True)
    name: Mapped[str] = mapped_column(String(100))


class Feedback(Id, Base):
    __tablename__ = "feedback"
    __table_args__ = (CheckConstraint("rating BETWEEN 1 AND 5"),)
    interview_id: Mapped[int] = fk("interviews.id", unique=True, ondelete="CASCADE")
    recommendation: Mapped[Recommendation] = mapped_column(enum_col(Recommendation))
    rating: Mapped[int]
    comments: Mapped[str] = mapped_column(Text, default="")
    submitted_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Notification(Id, Base):
    __tablename__ = "notifications"
    __table_args__ = (Index("ix_notification_user_read", "user_id", "is_read"),)
    user_id: Mapped[int] = fk("users.id", ondelete="CASCADE")
    interview_id: Mapped[int | None] = fk("interviews.id", ondelete="CASCADE")
    kind: Mapped[str] = mapped_column(String(40))
    message: Mapped[str] = mapped_column(String(300))
    is_read: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class AuditLog(Id, Base):
    __tablename__ = "audit_logs"
    actor_id: Mapped[int | None] = fk("users.id", ondelete="SET NULL")
    action: Mapped[str] = mapped_column(String(60))
    entity: Mapped[str] = mapped_column(String(40))
    entity_id: Mapped[int | None]
    detail: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
