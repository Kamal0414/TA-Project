"""Deterministic scheduling engine.

Daily/weekly capacity: panelist's local date, Monday-Sunday week.
Utilization: booked interviews in the slot's week / weekly_cap.
Holidays: matched on the slot's date in the business timezone.
Ranking: utilization, then same-day load, then least recently assigned, then user id.
"""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select

from . import models as m

RESERVING = (m.Status.PENDING, m.Status.ACCEPTED, m.Status.COMPLETED)
NEVER = datetime.min.replace(tzinfo=timezone.utc)


class SchedulingError(Exception):
    def __init__(self, reasons):
        self.reasons = reasons
        super().__init__(", ".join(reasons))


@dataclass
class Context:
    """Everything about one panelist, loaded once so slot checks stay in memory."""
    user: m.User
    windows: list
    blocks: list
    interviews: list


@dataclass(frozen=True)
class Slot:
    start: datetime
    end: datetime
    panelist_id: int
    panelist_name: str
    utilization: float
    daily_remaining: int
    weekly_remaining: int


def load_context(s, user, exclude_id=None):
    """exclude_id: ignore this interview (for rescheduling)."""
    def rows(model, *where):
        return list(s.scalars(select(model).where(model.panelist_id == user.id, *where)))

    where = [m.Interview.status.in_(RESERVING)]
    if exclude_id is not None:
        where.append(m.Interview.id != exclude_id)
    return Context(user, rows(m.Availability), rows(m.CalendarBlock), rows(m.Interview, *where))


def _week(d):
    return d - timedelta(days=d.weekday())


def load_counts(ctx, start):
    """(same day, same week) interview counts in the panelist's timezone."""
    tz = ZoneInfo(ctx.user.timezone)
    day = start.astimezone(tz).date()
    days = [i.start_at.astimezone(tz).date() for i in ctx.interviews]
    return days.count(day), sum(_week(d) == _week(day) for d in days)


def _available(ctx, start, end):
    tz = ZoneInfo(ctx.user.timezone)
    a, b = start.astimezone(tz), end.astimezone(tz)
    if a.date() != b.date():
        return False
    merged = []
    for lo, hi in sorted((w.start_time, w.end_time) for w in ctx.windows if w.weekday == a.weekday()):
        if merged and lo <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], hi)
        else:
            merged.append([lo, hi])
    return any(lo <= a.time() and b.time() <= hi for lo, hi in merged)


def violations(ctx, rule, holidays, skill_ids, level, start, end, now):
    """Reason codes that make this panelist ineligible for [start, end). Empty = eligible."""
    profile, out = ctx.user.profile, []
    if start <= now:
        out.append("in_past")
    if not ctx.user.is_active or profile is None:
        return out + ["inactive_panelist"]
    if not set(skill_ids) <= {k.id for k in ctx.user.skills}:
        out.append("skill_mismatch")
    if profile.max_level < level:
        out.append("level_mismatch")
    if start.astimezone(ZoneInfo(rule.business_timezone)).date() in holidays:
        out.append("holiday")
    if not _available(ctx, start, end):
        out.append("outside_availability")
    if any(b.start_at < end and b.end_at > start for b in ctx.blocks):
        out.append("calendar_block")
    gap = timedelta(minutes=rule.buffer_minutes)
    if any(i.start_at < end and i.end_at > start for i in ctx.interviews):
        out.append("double_booking")
    elif any(i.start_at < end + gap and i.end_at > start - gap for i in ctx.interviews):
        out.append("buffer")
    daily, weekly = load_counts(ctx, start)
    if daily >= profile.daily_cap:
        out.append("daily_capacity")
    if weekly >= profile.weekly_cap:
        out.append("weekly_capacity")
    return out


def _rank_key(ctx, start):
    daily, weekly = load_counts(ctx, start)
    last = max((i.created_at for i in ctx.interviews), default=NEVER)
    return weekly / ctx.user.profile.weekly_cap, daily, last, ctx.user.id


def find_slots(s, *, skill_ids, level, date_from: date, date_to: date, duration_minutes=60,
               panel_id=None, panelist_id=None, exclude_id=None, candidate_id=None, min_remaining=1,
               now=None, limit=None):
    """Eligible (slot, panelist) pairs, earliest first, best-ranked panelist first per time.
    Dates are inclusive, in the business timezone."""
    now = now or m.utcnow()
    rule = s.get(m.SchedulingRule, 1)
    holidays = set(s.scalars(select(m.BusinessHoliday.day)))
    query = select(m.User).join(m.PanelistProfile).where(m.User.is_active)
    if panel_id is not None:
        query = query.join(m.PanelMembership).where(m.PanelMembership.panel_id == panel_id)
    if panelist_id is not None:
        query = query.where(m.User.id == panelist_id)
    contexts = [load_context(s, u, exclude_id) for u in s.scalars(query)]

    busy = []
    if candidate_id is not None:
        busy = [(i.start_at, i.end_at) for i in s.scalars(select(m.Interview).where(
            m.Interview.candidate_id == candidate_id, m.Interview.status.in_(RESERVING)))
            if i.id != exclude_id]

    tz = ZoneInfo(rule.business_timezone)
    start = datetime.combine(date_from, time(), tz).astimezone(timezone.utc)
    stop = datetime.combine(date_to + timedelta(days=1), time(), tz).astimezone(timezone.utc)
    slots = []
    while start < stop:
        end = start + timedelta(minutes=duration_minutes)
        free = not any(a < end and b > start for a, b in busy)
        ok = [c for c in contexts if free
              and not violations(c, rule, holidays, skill_ids, level, start, end, now)
              and c.user.profile.weekly_cap - load_counts(c, start)[1] >= min_remaining]
        for c in sorted(ok, key=lambda c: _rank_key(c, start)):
            daily, weekly = load_counts(c, start)
            p = c.user.profile
            slots.append(Slot(start, end, c.user.id, c.user.name, round(weekly / p.weekly_cap, 2),
                              p.daily_cap - daily, p.weekly_cap - weekly))
            if limit and len(slots) >= limit:
                return slots
        start += timedelta(minutes=rule.slot_step_minutes)
    return slots


def book(session_factory, *, candidate_id, round_id, panelist_id, recruiter_id, start,
         requested_at=None, now=None, interview_id=None, after=None):
    """Re-validate and insert a PENDING interview in one locked transaction. Returns its id.
    With interview_id, reschedules that interview. after(session, interview) runs in the same
    transaction. SQLite: BEGIN IMMEDIATE serialises writers. PostgreSQL: row locks on panelist and candidate."""
    if start.tzinfo is None:
        raise SchedulingError(["naive_datetime"])
    now = now or m.utcnow()
    with session_factory() as s, s.begin():
        s.connection(execution_options={"immediate": True})
        candidate = s.get(m.Candidate, candidate_id, with_for_update=True)
        rnd = s.get(m.InterviewRound, round_id)
        profile = s.get(m.PanelistProfile, panelist_id, with_for_update=True)
        current = s.get(m.Interview, interview_id) if interview_id else None
        if interview_id and (not current or current.status not in (m.Status.PENDING, m.Status.ACCEPTED)):
            raise SchedulingError(["not_reschedulable"])
        if not (candidate and rnd and profile):
            raise SchedulingError(["not_found"])
        start = start.astimezone(timezone.utc)
        end = start + timedelta(minutes=rnd.duration_minutes)
        reasons = violations(load_context(s, profile.user, interview_id), s.get(m.SchedulingRule, 1),
                             set(s.scalars(select(m.BusinessHoliday.day))),
                             [rnd.skill_id], rnd.level, start, end, now)
        if s.scalar(select(m.Interview.id).where(
                m.Interview.candidate_id == candidate_id, m.Interview.status.in_(RESERVING),
                m.Interview.start_at < end, m.Interview.end_at > start,
                m.Interview.id != (interview_id or 0)).limit(1)):
            reasons.append("candidate_conflict")
        if reasons:
            raise SchedulingError(reasons)
        if current:
            interview = current
            interview.panelist_id, interview.start_at, interview.end_at = panelist_id, start, end
            interview.status, interview.responded_at = m.Status.PENDING, None
        else:
            interview = m.Interview(candidate_id=candidate_id, round_id=round_id,
                                    panelist_id=panelist_id, recruiter_id=recruiter_id,
                                    start_at=start, end_at=end, created_at=now,
                                    requested_at=requested_at or now)
            s.add(interview)
        s.flush()
        if after:
            after(s, interview)
        return interview.id
