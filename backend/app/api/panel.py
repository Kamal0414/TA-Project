"""Panel member self-service, plus notifications for every role."""
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select, update

from .. import models as m
from .. import schemas as sc
from .. import services
from ..deps import P, audit, current_user, get_db, get_or_404, require, tx
from ..scheduling import RESERVING

router = APIRouter(prefix="/api", tags=["panel and notifications"])


@router.put("/me/availability")
def set_availability(windows: list[sc.Window], request: Request, user=Depends(require(P))):
    with tx(request) as s:
        for old in s.scalars(select(m.Availability).where(m.Availability.panelist_id == user.id)):
            s.delete(old)
        s.add_all(m.Availability(panelist_id=user.id, **w.model_dump()) for w in windows)
        audit(s, user, "availability.updated", "user", user.id)
    return windows


@router.post("/me/blocks", status_code=201)
def add_block(data: sc.Block, request: Request, user=Depends(require(P))):
    with tx(request) as s:
        if s.scalar(select(m.Interview.id).where(
                m.Interview.panelist_id == user.id, m.Interview.status.in_(RESERVING),
                m.Interview.start_at < data.end, m.Interview.end_at > data.start).limit(1)):
            raise HTTPException(409, "An interview is already booked in that time")
        b = m.CalendarBlock(panelist_id=user.id, start_at=data.start, end_at=data.end,
                            reason=data.reason)
        s.add(b)
        s.flush()
        audit(s, user, "block.added", "block", b.id)
        return {"id": b.id, **data.model_dump()}


@router.delete("/me/blocks/{bid}", status_code=204)
def remove_block(bid: int, request: Request, user=Depends(require(P))):
    with tx(request) as s:
        b = get_or_404(s, m.CalendarBlock, bid)
        if b.panelist_id != user.id:
            raise HTTPException(403, "Not your block")
        s.delete(b)
        audit(s, user, "block.removed", "block", bid)


@router.put("/me/capacity")
def set_capacity(data: sc.Capacity, request: Request, user=Depends(require(P))):
    with tx(request) as s:
        p = get_or_404(s, m.PanelistProfile, user.id)
        p.daily_cap, p.weekly_cap = data.daily_cap, data.weekly_cap
        audit(s, user, "capacity.updated", "user", user.id, data.model_dump())
    return data


@router.get("/notifications", response_model=list[sc.NotificationOut])
def notifications(request: Request, user=Depends(current_user)):
    services.sync_reminders(request, user)
    with request.app.state.Session() as s:
        return s.scalars(select(m.Notification).where(m.Notification.user_id == user.id)
                         .order_by(m.Notification.id.desc()).limit(100)).all()


@router.post("/notifications/read-all", status_code=204)
def read_all(request: Request, user=Depends(current_user)):
    with tx(request) as s:
        s.execute(update(m.Notification).where(m.Notification.user_id == user.id)
                  .values(is_read=True))


@router.post("/notifications/{nid}/read", status_code=204)
def read_one(nid: int, request: Request, user=Depends(current_user)):
    with tx(request) as s:
        n = get_or_404(s, m.Notification, nid)
        if n.user_id != user.id:
            raise HTTPException(403, "Not your notification")
        n.is_read = True
