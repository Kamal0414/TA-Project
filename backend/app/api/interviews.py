from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import AwareDatetime
from sqlalchemy import select

from .. import models as m
from .. import schemas as sc
from .. import services
from ..deps import A, P, R, T, audit, current_user, get_db, get_or_404, require, tx
from ..reports import panelists
from ..scheduling import find_slots

router = APIRouter(prefix="/api", tags=["interviews"])


@router.get("/slots", response_model=list[sc.SlotOut])
def slots(date_from: date, date_to: date, round_id: int | None = None, skill_id: int | None = None,
          level: int = Query(1, ge=1, le=4), duration: int = Query(60, ge=15, le=240),
          panel_id: int | None = None, panelist_id: int | None = None,
          candidate_id: int | None = None, exclude_interview_id: int | None = None,
          min_remaining: int = Query(1, ge=1), limit: int = Query(100, ge=1, le=500),
          s=Depends(get_db), user=Depends(require(R))):
    if not 0 <= (date_to - date_from).days <= 31:
        raise HTTPException(422, "Date range must be 0 to 31 days")
    if round_id:
        rnd = get_or_404(s, m.InterviewRound, round_id)
        skill_id, level, duration = rnd.skill_id, rnd.level, rnd.duration_minutes
    if not skill_id:
        raise HTTPException(422, "Give round_id or skill_id")
    return find_slots(s, skill_ids=[skill_id], level=level, date_from=date_from, date_to=date_to,
                      duration_minutes=duration, panel_id=panel_id, panelist_id=panelist_id,
                      candidate_id=candidate_id, exclude_id=exclude_interview_id,
                      min_remaining=min_remaining, limit=limit)


@router.get("/panelists")
def list_panelists(skill_id: int | None = None, level: int = 1, min_remaining: int = 0,
                   s=Depends(get_db), user=Depends(require(R, T, A))):
    return [p for p in panelists(s, m.utcnow())
            if p["max_level"] >= level and p["weekly_remaining"] >= min_remaining
            and (skill_id is None or skill_id in [k["id"] for k in p["skills"]])]


@router.get("/panelists/{panelist_id}/calendar")
def calendar(panelist_id: int, s=Depends(get_db), user=Depends(current_user)):
    if user.role == P and user.id != panelist_id:
        raise HTTPException(403, "Not your calendar")
    profile = get_or_404(s, m.PanelistProfile, panelist_id)

    def rows(model):
        return s.scalars(select(model).where(model.panelist_id == panelist_id))

    return dict(
        timezone=profile.user.timezone, daily_cap=profile.daily_cap, weekly_cap=profile.weekly_cap,
        availability=[dict(weekday=w.weekday, start_time=w.start_time, end_time=w.end_time)
                      for w in rows(m.Availability)],
        blocks=[dict(id=b.id, start=b.start_at, end=b.end_at,
                     reason=b.reason if user.id == panelist_id else "Busy")
                for b in rows(m.CalendarBlock)],
        interviews=services.views(s, rows(m.Interview).all()))


@router.get("/interviews", response_model=list[sc.InterviewOut])
def interviews(status: m.Status | None = None, start_from: AwareDatetime | None = None,
               start_to: AwareDatetime | None = None, panelist_id: int | None = None,
               s=Depends(get_db), user=Depends(current_user)):
    q = select(m.Interview).order_by(m.Interview.start_at)
    if user.role == P:
        panelist_id = user.id
    if status is not None:
        q = q.where(m.Interview.status == status)
    if start_from is not None:
        q = q.where(m.Interview.start_at >= start_from)
    if start_to is not None:
        q = q.where(m.Interview.start_at < start_to)
    if panelist_id is not None:
        q = q.where(m.Interview.panelist_id == panelist_id)
    return services.views(s, s.scalars(q).all())


@router.post("/interviews", response_model=sc.InterviewOut, status_code=201)
def book_interview(data: sc.Book, request: Request, user=Depends(require(R))):
    return services.create(request, user, data)


@router.put("/interviews/{iid}/schedule", response_model=sc.InterviewOut)
def reschedule(iid: int, data: sc.Reschedule, request: Request, user=Depends(require(R))):
    return services.reschedule(request, user, iid, data)


@router.post("/interviews/{iid}/cancel", response_model=sc.InterviewOut)
def cancel(iid: int, data: sc.Cancel, request: Request, user=Depends(require(R))):
    return services.cancel(request, user, iid, data.reason)


@router.post("/interviews/{iid}/respond", response_model=sc.InterviewOut)
def respond(iid: int, data: sc.Respond, request: Request, user=Depends(require(P))):
    return services.respond(request, user, iid, data.action)


@router.post("/interviews/{iid}/feedback", response_model=sc.InterviewOut, status_code=201)
def submit_feedback(iid: int, data: sc.FeedbackIn, request: Request, user=Depends(require(P))):
    return services.feedback(request, user, iid, data)


@router.get("/interviews/{iid}/feedback")
def read_feedback(iid: int, s=Depends(get_db), user=Depends(current_user)):
    i = get_or_404(s, m.Interview, iid)
    if user.role == P and i.panelist_id != user.id:
        raise HTTPException(403, "Not your interview")
    f = s.scalar(select(m.Feedback).where(m.Feedback.interview_id == iid))
    if not f:
        raise HTTPException(404, "No feedback yet")
    return dict(recommendation=f.recommendation, rating=f.rating, comments=f.comments,
                submitted_at=f.submitted_at)


@router.get("/candidates")
def candidates(s=Depends(get_db), user=Depends(require(R, A))):
    return [dict(id=c.id, name=c.name, email=c.email)
            for c in s.scalars(select(m.Candidate).order_by(m.Candidate.name))]


@router.post("/candidates", status_code=201)
@router.put("/candidates/{cid}")
def save_candidate(data: sc.CandidateIn, request: Request, cid: int | None = None,
                   user=Depends(require(R, A))):
    cid = None if request.method == "POST" else cid
    with tx(request) as s:
        c = get_or_404(s, m.Candidate, cid) if cid else m.Candidate()
        c.name, c.email = data.name, data.email
        s.add(c)
        s.flush()
        audit(s, user, "candidate.saved", "candidate", c.id)
        return {"id": c.id, **data.model_dump()}


@router.delete("/candidates/{cid}", status_code=204)
def delete_candidate(cid: int, request: Request, user=Depends(require(R, A))):
    with tx(request) as s:
        s.delete(get_or_404(s, m.Candidate, cid))
        audit(s, user, "candidate.deleted", "candidate", cid)


@router.get("/requisitions")
def requisitions(s=Depends(get_db), user=Depends(require(R, A, T))):
    rounds = s.scalars(select(m.InterviewRound).order_by(m.InterviewRound.sequence)).all()
    return [dict(id=j.id, code=j.code, title=j.title, is_open=j.is_open,
                 rounds=[dict(id=r.id, name=r.name, skill_id=r.skill_id, level=r.level,
                              duration_minutes=r.duration_minutes, category=r.category)
                         for r in rounds if r.requisition_id == j.id])
            for j in s.scalars(select(m.JobRequisition))]


@router.post("/requisitions", status_code=201)
@router.put("/requisitions/{rid}")
def save_requisition(data: sc.RequisitionIn, request: Request, rid: int | None = None,
                     user=Depends(require(R, A))):
    rid = None if request.method == "POST" else rid
    with tx(request) as s:
        j = (get_or_404(s, m.JobRequisition, rid) if rid
             else m.JobRequisition(recruiter_id=user.id))
        j.code, j.title, j.is_open = data.code, data.title, data.is_open
        s.add(j)
        s.flush()
        audit(s, user, "requisition.saved", "requisition", j.id)
        return {"id": j.id, **data.model_dump()}


@router.post("/requisitions/{rid}/rounds", status_code=201)
def add_round(rid: int, data: sc.RoundIn, request: Request, user=Depends(require(R, A))):
    with tx(request) as s:
        get_or_404(s, m.JobRequisition, rid)
        get_or_404(s, m.Skill, data.skill_id)
        used = s.scalars(select(m.InterviewRound.sequence).where(
            m.InterviewRound.requisition_id == rid)).all()
        r = m.InterviewRound(requisition_id=rid, sequence=max(used, default=0) + 1,
                             **data.model_dump())
        s.add(r)
        s.flush()
        audit(s, user, "round.created", "round", r.id)
        return {"id": r.id, **data.model_dump()}


@router.delete("/rounds/{rid}", status_code=204)
def delete_round(rid: int, request: Request, user=Depends(require(R, A))):
    with tx(request) as s:
        s.delete(get_or_404(s, m.InterviewRound, rid))
        audit(s, user, "round.deleted", "round", rid)
