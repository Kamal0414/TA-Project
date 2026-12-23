"""Interview workflow. Routes stay thin; rules live here and in scheduling.py."""
from fastapi import HTTPException
from sqlalchemy import select

from . import models as m
from .deps import audit, get_or_404, notify, tx
from .scheduling import book

OPEN = (m.Status.PENDING, m.Status.ACCEPTED)


def views(s, interviews):
    fed = set(s.scalars(select(m.Feedback.interview_id)))
    out = []
    for i in interviews:
        rnd = s.get(m.InterviewRound, i.round_id)
        ref = lambda model, ident: {"id": ident, "name": s.get(model, ident).name}
        out.append(dict(
            id=i.id, status=i.status, start=i.start_at, end=i.end_at,
            candidate=ref(m.Candidate, i.candidate_id), panelist=ref(m.User, i.panelist_id),
            recruiter=ref(m.User, i.recruiter_id), round_id=rnd.id, round_name=rnd.name,
            category=rnd.category, job_title=s.get(m.JobRequisition, rnd.requisition_id).title,
            skill=s.get(m.Skill, rnd.skill_id).name, has_feedback=i.id in fed,
            cancel_reason=i.cancel_reason, requested_at=i.requested_at,
            responded_at=i.responded_at))
    return out


def view(request, interview_id):
    with request.app.state.Session() as s:
        return views(s, [get_or_404(s, m.Interview, interview_id)])[0]


def when(i):
    return f"{i.start_at:%d %b %H:%M} UTC"


def create(request, actor, data):
    def after(s, i):
        notify(s, i.panelist_id, "booking", f"New interview request for {when(i)}.", i.id)
        notify(s, actor.id, "pending_confirmation", f"Awaiting confirmation for {when(i)}.", i.id)
        audit(s, actor, "interview.booked", "interview", i.id)

    iid = book(request.app.state.Session, recruiter_id=actor.id, after=after, **data.model_dump())
    return view(request, iid)


def reschedule(request, actor, interview_id, data):
    with request.app.state.Session() as s:
        old = get_or_404(s, m.Interview, interview_id)
    previous, panelist = old.panelist_id, data.panelist_id or old.panelist_id

    def after(s, i):
        notify(s, i.panelist_id, "reschedule", f"Interview moved to {when(i)}. Please confirm.", i.id)
        if previous != i.panelist_id:
            notify(s, previous, "reschedule", "An interview was reassigned from you.", i.id)
        if i.recruiter_id != actor.id:
            notify(s, i.recruiter_id, "reschedule", f"Interview moved to {when(i)}.", i.id)
        audit(s, actor, "interview.rescheduled", "interview", i.id, f"to {i.start_at.isoformat()}")

    book(request.app.state.Session, candidate_id=old.candidate_id, round_id=old.round_id,
         panelist_id=panelist, recruiter_id=old.recruiter_id, start=data.start,
         interview_id=interview_id, after=after)
    return view(request, interview_id)


def cancel(request, actor, interview_id, reason):
    with tx(request) as s:
        i = get_or_404(s, m.Interview, interview_id)
        if i.status not in OPEN:
            raise HTTPException(409, "Only pending or accepted interviews can be cancelled")
        i.status, i.cancel_reason = m.Status.CANCELLED, reason
        notify(s, i.panelist_id, "cancellation", f"Interview on {when(i)} was cancelled.", i.id)
        if i.recruiter_id != actor.id:
            notify(s, i.recruiter_id, "cancellation", f"Interview on {when(i)} was cancelled.", i.id)
        audit(s, actor, "interview.cancelled", "interview", i.id, reason)
    return view(request, interview_id)


def own(s, actor, interview_id):
    i = get_or_404(s, m.Interview, interview_id)
    if i.panelist_id != actor.id:
        raise HTTPException(403, "Not your interview")
    return i


def respond(request, actor, interview_id, action):
    with tx(request) as s:
        i = own(s, actor, interview_id)
        if i.status != m.Status.PENDING:
            raise HTTPException(409, "Interview is not pending")
        if action == "accept" and i.start_at <= m.utcnow():
            raise HTTPException(409, "Interview time has passed")
        i.status = m.Status.ACCEPTED if action == "accept" else m.Status.REJECTED
        i.responded_at = m.utcnow()
        notify(s, i.recruiter_id, i.status.value,
               f"{actor.name} {i.status.value} the interview on {when(i)}.", i.id)
        audit(s, actor, f"interview.{i.status.value}", "interview", i.id)
    return view(request, interview_id)


def feedback(request, actor, interview_id, data):
    with tx(request) as s:
        i = own(s, actor, interview_id)
        if i.status not in (m.Status.ACCEPTED, m.Status.COMPLETED) or i.end_at > m.utcnow():
            raise HTTPException(409, "Feedback opens after an accepted interview ends")
        if s.scalar(select(m.Feedback.id).where(m.Feedback.interview_id == i.id)):
            raise HTTPException(409, "Feedback already submitted")
        s.add(m.Feedback(interview_id=i.id, **data.model_dump()))
        i.status, i.completed_at = m.Status.COMPLETED, i.end_at
        audit(s, actor, "feedback.submitted", "interview", i.id)
    return view(request, interview_id)


def sync_reminders(request, user):
    """Create each missing 'feedback pending' notification once, when notifications are read."""
    if user.role != m.Role.PANEL_MEMBER:
        return
    with tx(request) as s:
        done = select(m.Feedback.interview_id)
        sent = select(m.Notification.interview_id).where(
            m.Notification.kind == "feedback_pending", m.Notification.interview_id.is_not(None))
        for i in s.scalars(select(m.Interview).where(
                m.Interview.panelist_id == user.id, m.Interview.end_at <= m.utcnow(),
                m.Interview.status.in_((m.Status.ACCEPTED, m.Status.COMPLETED)),
                m.Interview.id.not_in(done), m.Interview.id.not_in(sent))):
            notify(s, user.id, "feedback_pending", f"Feedback is pending for {when(i)}.", i.id)
