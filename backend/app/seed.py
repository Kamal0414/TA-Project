"""python -m app.seed [--reset]   Synthetic demo data, dated relative to today."""
import os
import sys
from datetime import time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select

from . import models as m
from .database import Base, init_db, make_engine
from .scheduling import book, find_slots

SKILLS = [("Java", "Java"), ("Spring Boot", "Java"), ("Python", "Python"), ("React", "React"),
          ("AWS", "AWS"), ("Data Engineering", "Data"), ("System Design", "Architecture")]
# name, timezone, level, daily cap, weekly cap, skills
PANELISTS = [
    ("Sarah Chen", "UTC", 4, 3, 8, "Python,AWS,System Design"),
    ("Michael Brown", "Europe/London", 3, 2, 6, "Python,Data Engineering,System Design"),
    ("David Kim", "UTC", 3, 2, 6, "Python,Java,Spring Boot"),
    ("Priya Nair", "Asia/Kolkata", 4, 2, 5, "Java,Spring Boot,System Design"),
    ("Sarah Patel", "Europe/London", 3, 3, 7, "React,AWS"),
    ("Omar Haddad", "Asia/Dubai", 2, 2, 6, "React,Python"),
    ("Elena Rossi", "Europe/Berlin", 3, 2, 5, "Data Engineering,AWS"),
    ("James Okafor", "America/New_York", 4, 2, 4, "Java,AWS,System Design"),
]
# title, round name, skill, level, category
JOBS = [
    ("Backend Developer", "Java Coding", "Java", 2, m.Category.TECHNICAL),
    ("Platform Architect", "System Design", "System Design", 3, m.Category.SYSTEM_DESIGN),
    ("Python Engineer", "Python Coding", "Python", 2, m.Category.TECHNICAL),
    ("Frontend Developer", "React Round", "React", 2, m.Category.TECHNICAL),
    ("Data Engineer", "Data Pipelines", "Data Engineering", 3, m.Category.TECHNICAL),
    ("Cloud Engineer", "AWS Round", "AWS", 3, m.Category.TECHNICAL),
]
CANDIDATES = ["John Doe", "Jane Smith", "Alex Johnson", "Maria Garcia", "Wei Zhang",
              "Fatima Ali", "Lucas Silva", "Aisha Khan", "Noah Meyer", "Sofia Lopez",
              "Ravi Kumar", "Emma Wilson", "Kenji Sato", "Nina Petrova", "Daniel Cohen",
              "Grace Lee", "Marco Bianchi", "Zara Ahmed", "Ivan Horvat", "Leila Haddad",
              "Oscar Lindqvist", "Mei Tanaka", "Pedro Alves"]
S = m.Status
# (from day, to day, final status), relative to today
PLAN = [(-18, -14, S.COMPLETED), (-16, -12, S.COMPLETED), (-13, -9, S.COMPLETED),
        (-11, -7, S.COMPLETED), (-9, -5, S.CANCELLED), (-7, -3, S.COMPLETED),
        (-5, -1, S.COMPLETED), (-4, -1, S.COMPLETED), (-4, -1, S.REJECTED),
        (0, 4, S.ACCEPTED), (0, 4, S.PENDING), (1, 5, S.ACCEPTED), (2, 6, S.PENDING),
        (3, 7, S.ACCEPTED), (4, 8, S.CANCELLED), (6, 10, S.PENDING),
        (7, 11, S.ACCEPTED), (8, 12, S.REJECTED)]


def seed(engine, reset=False, now=None):
    Session = init_db(engine)
    with Session() as s:
        populated = s.scalar(select(m.User.id).limit(1)) is not None
    if populated and not reset:
        raise RuntimeError("Database has data. Use --reset to erase and reseed.")
    if reset:
        Base.metadata.drop_all(engine)
        Session = init_db(engine)

    now = now or m.utcnow()
    biz = os.getenv("BUSINESS_TZ", "UTC")
    today = now.astimezone(ZoneInfo(biz)).date()

    with Session.begin() as s:
        def user(name, role, tz=biz):
            u = m.User(name=name, role=role, timezone=tz,
                       email=name.lower().replace(" ", ".") + "@demo.example")
            s.add(u)
            return u

        admin = user("Admin User", m.Role.ADMIN)
        user("Tom Harris", m.Role.TA_MANAGER)
        recruiters = [user("Rachel Green", m.Role.RECRUITER), user("Ben Carter", m.Role.RECRUITER)]
        skills = {n: m.Skill(name=n, technology=t) for n, t in SKILLS}
        s.add_all(skills.values())
        panels = {t: m.Panel(name=f"{t} Panel") for _, t in SKILLS}
        s.add_all(panels.values())
        people = []
        for name, tz, level, daily, weekly, names in PANELISTS:
            u = user(name, m.Role.PANEL_MEMBER, tz)
            u.profile = m.PanelistProfile(max_level=level, daily_cap=daily, weekly_cap=weekly)
            u.skills = [skills[n] for n in names.split(",")]
            for t in {k.technology for k in u.skills}:
                panels[t].members.append(u)
            people.append(u)
        s.flush()
        s.add_all(m.Availability(panelist_id=u.id, weekday=d, start_time=time(9), end_time=time(17))
                  for u in people for d in range(5))
        for n, u in enumerate(people[:4]):
            start = now.replace(hour=12, minute=0, second=0, microsecond=0) + timedelta(days=n + 1)
            s.add(m.CalendarBlock(panelist_id=u.id, start_at=start,
                                  end_at=start + timedelta(hours=2), reason="Team meeting"))
        holiday = today + timedelta(days=10)
        while holiday.weekday() > 4:
            holiday += timedelta(days=1)
        s.add(m.BusinessHoliday(day=holiday, name="Company Holiday (demo)"))
        s.add(m.SchedulingRule(id=1, business_timezone=biz))
        rounds = []
        for n, (title, rname, skill, level, cat) in enumerate(JOBS):
            job = m.JobRequisition(code=f"REQ-{101 + n}", title=title,
                                   recruiter_id=recruiters[n % 2].id)
            s.add(job)
            s.flush()
            rnd = m.InterviewRound(requisition_id=job.id, sequence=1, name=rname,
                                   skill_id=skills[skill].id, level=level, category=cat)
            s.add(rnd)
            rounds.append((rnd, job.recruiter_id))
        candidates = [m.Candidate(name=n, email=n.lower().replace(" ", ".") + "@mail.example")
                      for n in CANDIDATES]
        s.add_all(candidates)

    past = now - timedelta(days=45)  # lets the engine validate historical bookings too
    plan = [(*row, rounds[n % len(rounds)], None) for n, row in enumerate(PLAN)]
    monday = -today.weekday()  # fill one panelist's current week so "overloaded" has an example
    plan += [(monday + d, monday + d, None, rounds[d % 2], people[-1].id) for d in range(5)]
    for n, (lo, hi, status, (rnd, recruiter_id), panelist_id) in enumerate(plan):
        with Session() as s:
            slots = find_slots(s, skill_ids=[rnd.skill_id], level=rnd.level, now=past,
                               panelist_id=panelist_id,
                               date_from=today + timedelta(days=lo),
                               date_to=today + timedelta(days=hi))
        if not slots:
            continue
        # spread across the window and working hours
        slot = [x for x in slots if x.start >= slots[0].start + timedelta(hours=n % 4)] or slots
        slot = slot[0]
        status = status or (S.COMPLETED if slot.end < now else S.ACCEPTED)
        booked = min(now, slot.start) - timedelta(days=2, hours=n)
        iid = book(Session, candidate_id=candidates[n].id, round_id=rnd.id,
                   panelist_id=slot.panelist_id, recruiter_id=recruiter_id, start=slot.start,
                   requested_at=booked - timedelta(hours=6 + n * 5), now=booked)
        with Session.begin() as s:
            i = s.get(m.Interview, iid)
            i.status = status
            if status != S.PENDING:
                i.responded_at = booked + timedelta(hours=4)
            if status == S.CANCELLED:
                i.cancel_reason = "Candidate unavailable"
            if status == S.COMPLETED:
                i.completed_at = i.end_at
                if n not in (6, 7):  # leave two with feedback pending
                    s.add(m.Feedback(interview_id=iid, rating=3 + n % 3,
                                     recommendation=m.Recommendation.HIRE,
                                     comments="Solid fundamentals (demo).",
                                     submitted_at=i.end_at))
                else:
                    s.add(m.Notification(user_id=i.panelist_id, interview_id=iid,
                                         kind="feedback_pending", message="Feedback is pending."))
            if status == S.PENDING:
                s.add(m.Notification(user_id=i.panelist_id, interview_id=iid,
                                     kind="booking", message="New interview request."))
            s.add(m.AuditLog(actor_id=recruiter_id, action="interview.booked",
                             entity="interview", entity_id=iid, created_at=booked))
    with Session.begin() as s:
        s.add(m.AuditLog(actor_id=admin.id, action="data.seeded", entity="system"))
    return Session


if __name__ == "__main__":
    seed(make_engine(), reset="--reset" in sys.argv)
    print("Seed complete.")
