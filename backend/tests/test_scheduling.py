from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time, timedelta, timezone
from threading import Barrier

import pytest
from sqlalchemy import func, select

from app import models as m
from app.database import init_db, make_engine
from app.scheduling import SchedulingError, book, find_slots
from app.seed import seed

NOW = datetime(2027, 1, 4, tzinfo=timezone.utc)  # Monday


def at(day, hour, minute=0, month=1):
    return datetime(2027, month, day, hour, minute, tzinfo=timezone.utc)


class World:
    def __init__(self, path):
        self.engine = make_engine(f"sqlite:///{path}")
        self.Session = init_db(self.engine)
        with self.Session.begin() as s:
            self.recruiter = m.User(name="R", email="r@x", role=m.Role.RECRUITER)
            self.skill = m.Skill(name="Python", technology="Python")
            s.add_all([self.recruiter, self.skill, m.SchedulingRule(id=1)])
            s.flush()
            job = m.JobRequisition(code="J1", title="Dev", recruiter_id=self.recruiter.id)
            s.add(job)
            s.flush()
            self.round = m.InterviewRound(requisition_id=job.id, sequence=1, name="R1",
                                          skill_id=self.skill.id, level=2)
            s.add(self.round)
        self.n = 0

    def panelist(self, tz="UTC", level=3, daily=3, weekly=10, skilled=True):
        self.n += 1
        with self.Session.begin() as s:
            u = m.User(name=f"P{self.n}", email=f"p{self.n}@x", role=m.Role.PANEL_MEMBER, timezone=tz)
            u.profile = m.PanelistProfile(max_level=level, daily_cap=daily, weekly_cap=weekly)
            if skilled:
                u.skills = [s.get(m.Skill, self.skill.id)]
            s.add(u)
            s.flush()
            s.add_all(m.Availability(panelist_id=u.id, weekday=d, start_time=time(9),
                                     end_time=time(17)) for d in range(5))
        return u.id

    def add(self, obj):
        with self.Session.begin() as s:
            s.add(obj)

    def candidate(self):
        self.n += 1
        c = m.Candidate(name=f"C{self.n}", email=f"c{self.n}@x")
        self.add(c)
        return c.id

    def book(self, pid, start, cid=None):
        return book(self.Session, candidate_id=cid or self.candidate(), round_id=self.round.id,
                    panelist_id=pid, recruiter_id=self.recruiter.id, start=start, now=NOW)

    def rejects(self, pid, start, reason, cid=None):
        with pytest.raises(SchedulingError) as e:
            self.book(pid, start, cid)
        assert reason in e.value.reasons

    def slots(self, day=date(2027, 1, 5), **kw):
        with self.Session() as s:
            return find_slots(s, skill_ids=[self.skill.id], level=2, date_from=day,
                              date_to=day, now=NOW, **kw)


@pytest.fixture
def w(tmp_path):
    world = World(tmp_path / "t.db")
    yield world
    world.engine.dispose()


def test_overlap_and_buffer(w):
    p = w.panelist()
    w.book(p, at(5, 10))
    w.rejects(p, at(5, 10, 30), "double_booking")
    w.rejects(p, at(5, 11, 15), "buffer")  # 15 min gap after
    w.rejects(p, at(5, 8, 45), "buffer")
    w.book(p, at(5, 11, 30))  # exactly 30 min


@pytest.mark.parametrize("status", [m.Status.REJECTED, m.Status.CANCELLED])
def test_released_statuses_free_the_slot(w, status):
    p = w.panelist()
    iid = w.book(p, at(5, 10))
    with w.Session.begin() as s:
        s.get(m.Interview, iid).status = status
    w.book(p, at(5, 10))


def test_daily_capacity(w):
    p = w.panelist(daily=2)
    w.book(p, at(5, 9))
    w.book(p, at(5, 11))
    w.rejects(p, at(5, 14), "daily_capacity")
    w.book(p, at(6, 9))


def test_weekly_capacity(w):
    p = w.panelist(weekly=2)
    w.book(p, at(5, 9))
    w.book(p, at(6, 9))
    w.rejects(p, at(7, 9), "weekly_capacity")
    w.book(p, at(11, 9))  # next week


def test_holiday_and_calendar_block(w):
    p = w.panelist()
    w.add(m.BusinessHoliday(day=date(2027, 1, 6), name="H"))
    w.add(m.CalendarBlock(panelist_id=p, start_at=at(5, 12), end_at=at(5, 13)))
    w.rejects(p, at(6, 10), "holiday")
    w.rejects(p, at(5, 11, 30), "calendar_block")
    assert w.slots(date(2027, 1, 6)) == []


def test_timezones_and_dst(w):
    p = w.panelist(tz="America/New_York")
    w.rejects(p, at(12, 13, month=3), "outside_availability")  # 08:00 EST
    w.book(p, at(15, 13, month=3))  # 09:00 EDT
    with pytest.raises(SchedulingError):
        w.book(p, datetime(2027, 1, 5, 15))  # naive
    ist = timezone(timedelta(hours=5, minutes=30))
    iid = w.book(p, datetime(2027, 1, 5, 20, 0, tzinfo=ist))  # 14:30 UTC
    with w.Session() as s:
        assert s.get(m.Interview, iid).start_at == at(5, 14, 30)


def test_skill_and_level(w):
    good = w.panelist()
    junior, unskilled = w.panelist(level=1), w.panelist(skilled=False)
    assert {x.panelist_id for x in w.slots()} == {good}
    w.rejects(junior, at(5, 10), "level_mismatch")
    w.rejects(unskilled, at(5, 10), "skill_mismatch")


def test_workload_balancing_and_rotation(w):
    a, b = w.panelist(), w.panelist()
    assert w.slots(limit=1)[0].panelist_id == a  # full tie: lowest id
    w.book(a, at(6, 10))
    assert w.slots(limit=1)[0].panelist_id == b  # lower utilization
    iid = w.book(b, at(7, 10))
    with w.Session.begin() as s:
        s.get(m.Interview, iid).created_at = NOW - timedelta(days=1)
    assert w.slots(limit=1)[0].panelist_id == b  # equal load: least recently assigned


def test_past_and_candidate_conflict(w):
    a, b, c = w.panelist(), w.panelist(), w.candidate()
    w.rejects(a, at(1, 10), "in_past")
    w.book(a, at(5, 10), c)
    w.rejects(b, at(5, 10), "candidate_conflict", c)


def test_concurrent_booking_allows_exactly_one(w):
    p = w.panelist()
    candidates = [w.candidate() for _ in range(8)]
    gate = Barrier(8)

    def attempt(cid):
        gate.wait()
        try:
            w.book(p, at(5, 10), cid)
            return "booked"
        except SchedulingError as e:
            return e.reasons[0]

    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(attempt, candidates))
    assert sorted(results) == ["booked"] + ["double_booking"] * 7


@pytest.mark.parametrize("offset", range(7))  # seed must work on any weekday
def test_seed_and_reset(tmp_path, offset):
    engine = make_engine(f"sqlite:///{tmp_path / 's.db'}")
    now = NOW + timedelta(days=offset, hours=12)
    Session = seed(engine, now=now)
    with pytest.raises(RuntimeError):
        seed(engine, now=now)
    seed(engine, reset=True, now=now)
    with Session() as s:
        assert s.scalar(select(func.count(m.Interview.id))) == 18
        assert set(s.scalars(select(m.Interview.status))) == set(m.Status)
        assert set(s.scalars(select(m.User.role))) == set(m.Role)
        for model in (m.Feedback, m.Notification, m.CalendarBlock, m.AuditLog):
            assert s.scalar(select(func.count()).select_from(model)) > 0
    engine.dispose()
