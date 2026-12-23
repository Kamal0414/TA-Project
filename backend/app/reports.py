"""KPI definitions. All figures are computed from database rows.

today            pending/accepted/completed starting today (business timezone)
upcoming         pending/accepted starting in the future
turnaround_hours mean(responded_at - requested_at) over accepted and completed
sla_compliance   confirmed within sla_hours / (confirmed + pending already older than sla_hours)
cancellation     cancelled / all interviews
completion       completed / (completed + cancelled)
pending_feedback ended, accepted or completed, without feedback
utilization      this week's pending+accepted+completed / weekly cap (panelist timezone)
Rates are percentages; null when the denominator is zero.
"""
from collections import Counter
from datetime import timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from . import models as m
from .scheduling import load_context, load_counts

S = m.Status


def pct(a, b):
    return round(100 * a / b, 1) if b else None


def panelists(s, now):
    out = []
    for u in s.scalars(select(m.User).join(m.PanelistProfile).where(
            m.User.is_active, m.User.role == m.Role.PANEL_MEMBER).order_by(m.User.name)):
        day, week = load_counts(load_context(s, u), now)
        p = u.profile
        out.append(dict(id=u.id, name=u.name, timezone=u.timezone, max_level=p.max_level,
                        skills=[{"id": k.id, "name": k.name} for k in u.skills],
                        daily_cap=p.daily_cap, weekly_cap=p.weekly_cap, booked_this_week=week,
                        daily_remaining=max(p.daily_cap - day, 0),
                        weekly_remaining=max(p.weekly_cap - week, 0),
                        utilization=pct(week, p.weekly_cap)))
    return out


def kpis(s, interviews, now):
    rule = s.get(m.SchedulingRule, 1)
    tz = ZoneInfo(rule.business_timezone)
    today = now.astimezone(tz).date()
    count = Counter(i.status for i in interviews)
    confirmed = [i for i in interviews
                 if i.status in (S.ACCEPTED, S.COMPLETED) and i.responded_at]
    hours = [(i.responded_at - i.requested_at).total_seconds() / 3600 for i in confirmed]
    sla = timedelta(hours=rule.sla_hours)
    overdue = sum(i.status == S.PENDING and now - i.requested_at > sla for i in interviews)
    fed = set(s.scalars(select(m.Feedback.interview_id)))
    return dict(
        total=len(interviews),
        today=sum(i.status in (S.PENDING, S.ACCEPTED, S.COMPLETED)
                  and i.start_at.astimezone(tz).date() == today for i in interviews),
        upcoming=sum(i.status in (S.PENDING, S.ACCEPTED) and i.start_at > now for i in interviews),
        pending_confirmations=sum(i.status == S.PENDING and i.start_at > now for i in interviews),
        cancelled=count[S.CANCELLED], completed=count[S.COMPLETED],
        turnaround_hours=round(sum(hours) / len(hours), 1) if hours else None,
        sla_hours=rule.sla_hours,
        sla_compliance=pct(sum(h <= rule.sla_hours for h in hours), len(hours) + overdue),
        cancellation_rate=pct(count[S.CANCELLED], len(interviews)),
        completion_rate=pct(count[S.COMPLETED], count[S.COMPLETED] + count[S.CANCELLED]),
        pending_feedback=sum(i.status in (S.ACCEPTED, S.COMPLETED) and i.end_at <= now
                             and i.id not in fed for i in interviews))


def summary(s, now, high=80.0, low=30.0):
    interviews = list(s.scalars(select(m.Interview)))
    people = panelists(s, now)
    tz = ZoneInfo(s.get(m.SchedulingRule, 1).business_timezone)
    tech = dict(s.execute(select(m.InterviewRound.id, m.Skill.technology).join(
        m.Skill, m.Skill.id == m.InterviewRound.skill_id)).all())
    trend = {}
    for i in interviews:
        d = i.start_at.astimezone(tz).date()
        row = trend.setdefault(d - timedelta(days=d.weekday()), [0, 0])
        row[0] += i.status != S.REJECTED
        row[1] += i.status == S.COMPLETED
    return dict(
        kpis=kpis(s, interviews, now),
        by_status={x.value: sum(i.status == x for i in interviews) for x in S},
        by_technology=dict(Counter(tech[i.round_id] for i in interviews).most_common()),
        trends=[{"week": w, "scheduled": v[0], "completed": v[1]}
                for w, v in sorted(trend.items())][-8:],
        utilization=pct(sum(p["booked_this_week"] for p in people),
                        sum(p["weekly_cap"] for p in people)),
        panelists=people,
        overloaded=[p["name"] for p in people if p["utilization"] >= high],
        underutilized=[p["name"] for p in people if p["utilization"] <= low])


def dashboard(s, user, now):
    where = [m.Interview.panelist_id == user.id] if user.role == m.Role.PANEL_MEMBER else []
    data = kpis(s, list(s.scalars(select(m.Interview).where(*where))), now)
    if user.role == m.Role.PANEL_MEMBER:
        mine = next((p for p in panelists(s, now) if p["id"] == user.id), {})
        data |= {k: mine.get(k) for k in
                 ("utilization", "daily_remaining", "weekly_remaining")}
    elif user.role == m.Role.TA_MANAGER:
        full = summary(s, now)
        data |= {k: full[k] for k in ("utilization", "by_status", "by_technology")}
    elif user.role == m.Role.ADMIN:
        def n(col, *w):
            return s.scalar(select(func.count(col)).where(*w))
        data = dict(users=n(m.User.id), panel_members=n(m.User.id, m.User.role == m.Role.PANEL_MEMBER),
                    skills=n(m.Skill.id), technologies=n(m.Skill.technology.distinct()),
                    holidays=n(m.BusinessHoliday.id), audit_logs=n(m.AuditLog.id))
    return data
