from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select

from .. import models as m
from .. import schemas as sc
from ..deps import A, audit, current_user, get_db, get_or_404, require, tx
from ..seed import seed

router = APIRouter(prefix="/api", tags=["admin"])
admin = require(A)


def has_open(s, user_id):
    return s.scalar(select(m.Interview.id).where(
        m.Interview.panelist_id == user_id, m.Interview.end_at > m.utcnow(),
        m.Interview.status.in_((m.Status.PENDING, m.Status.ACCEPTED))).limit(1))


@router.get("/users", response_model=list[sc.UserOut])
def users(s=Depends(get_db), user=Depends(admin)):
    return s.scalars(select(m.User).order_by(m.User.name)).all()


@router.post("/users", response_model=sc.UserOut, status_code=201)
@router.put("/users/{uid}", response_model=sc.UserOut)
def save_user(data: sc.UserIn, request: Request, uid: int | None = None, user=Depends(admin)):
    """Users are deactivated (is_active=false), never deleted, to keep history."""
    uid = None if request.method == "POST" else uid
    with tx(request) as s:
        u = get_or_404(s, m.User, uid) if uid else m.User()
        if uid == user.id and (data.role != A or not data.is_active):
            raise HTTPException(409, "You cannot demote or deactivate yourself")
        if uid and (data.role != u.role or not data.is_active) and has_open(s, uid):
            raise HTTPException(409, "Reassign or cancel this user's upcoming interviews first")
        for k, v in data.model_dump().items():
            setattr(u, k, v)
        s.add(u)
        s.flush()
        if u.role == m.Role.PANEL_MEMBER and not s.get(m.PanelistProfile, u.id):
            s.add(m.PanelistProfile(user_id=u.id, max_level=1))
        audit(s, user, "user.saved", "user", u.id, f"role={u.role.value} active={u.is_active}")
        return u


@router.put("/panelists/{uid}")
def save_panelist(uid: int, data: sc.PanelistIn, request: Request, user=Depends(admin)):
    with tx(request) as s:
        p = get_or_404(s, m.PanelistProfile, uid)
        p.max_level, p.daily_cap, p.weekly_cap = data.max_level, data.daily_cap, data.weekly_cap
        p.user.timezone = data.timezone
        p.user.skills = [get_or_404(s, m.Skill, k) for k in set(data.skill_ids)]
        audit(s, user, "panelist.updated", "user", uid, data.model_dump())
    return data


@router.get("/skills")
def skills(s=Depends(get_db), user=Depends(current_user)):
    return [dict(id=k.id, name=k.name, technology=k.technology)
            for k in s.scalars(select(m.Skill).order_by(m.Skill.name))]


@router.post("/skills", status_code=201)
@router.put("/skills/{kid}")
def save_skill(data: sc.SkillIn, request: Request, kid: int | None = None, user=Depends(admin)):
    kid = None if request.method == "POST" else kid
    with tx(request) as s:
        k = get_or_404(s, m.Skill, kid) if kid else m.Skill()
        k.name, k.technology = data.name, data.technology
        s.add(k)
        s.flush()
        audit(s, user, "skill.saved", "skill", k.id)
        return {"id": k.id, **data.model_dump()}


@router.delete("/skills/{kid}", status_code=204)
def delete_skill(kid: int, request: Request, user=Depends(admin)):
    with tx(request) as s:
        k = get_or_404(s, m.Skill, kid)
        if s.scalar(select(m.PanelistSkill.user_id).where(m.PanelistSkill.skill_id == kid).limit(1)):
            raise HTTPException(409, "Skill is mapped to panelists")
        s.delete(k)
        audit(s, user, "skill.deleted", "skill", kid)


@router.get("/panels")
def panels(s=Depends(get_db), user=Depends(current_user)):
    return [dict(id=p.id, name=p.name, members=[dict(id=u.id, name=u.name) for u in p.members])
            for p in s.scalars(select(m.Panel).order_by(m.Panel.name))]


@router.post("/panels", status_code=201)
@router.put("/panels/{pid}")
def save_panel(data: sc.PanelIn, request: Request, pid: int | None = None, user=Depends(admin)):
    pid = None if request.method == "POST" else pid
    with tx(request) as s:
        p = get_or_404(s, m.Panel, pid) if pid else m.Panel()
        p.name = data.name
        ids = set(data.member_ids)
        for uid in ids:
            get_or_404(s, m.PanelistProfile, uid)
        p.members = [s.get(m.User, uid) for uid in ids]
        s.add(p)
        s.flush()
        audit(s, user, "panel.saved", "panel", p.id, data.model_dump())
        return {"id": p.id, **data.model_dump()}


@router.delete("/panels/{pid}", status_code=204)
def delete_panel(pid: int, request: Request, user=Depends(admin)):
    with tx(request) as s:
        s.delete(get_or_404(s, m.Panel, pid))
        audit(s, user, "panel.deleted", "panel", pid)


@router.get("/rules", response_model=sc.RulesIn)
def rules(s=Depends(get_db), user=Depends(current_user)):
    return sc.RulesIn.model_validate(s.get(m.SchedulingRule, 1), from_attributes=True)


@router.put("/rules", response_model=sc.RulesIn)
def save_rules(data: sc.RulesIn, request: Request, user=Depends(admin)):
    with tx(request) as s:
        rule = s.get(m.SchedulingRule, 1)
        for k, v in data.model_dump().items():
            setattr(rule, k, v)
        audit(s, user, "rules.updated", "rules", 1, data.model_dump())
    return data


@router.get("/holidays")
def holidays(s=Depends(get_db), user=Depends(current_user)):
    return [dict(id=h.id, day=h.day, name=h.name)
            for h in s.scalars(select(m.BusinessHoliday).order_by(m.BusinessHoliday.day))]


@router.post("/holidays", status_code=201)
def add_holiday(data: sc.HolidayIn, request: Request, user=Depends(admin)):
    with tx(request) as s:
        h = m.BusinessHoliday(day=data.day, name=data.name)
        s.add(h)
        s.flush()
        audit(s, user, "holiday.added", "holiday", h.id, data.day)
        return {"id": h.id, **data.model_dump()}


@router.delete("/holidays/{hid}", status_code=204)
def delete_holiday(hid: int, request: Request, user=Depends(admin)):
    with tx(request) as s:
        s.delete(get_or_404(s, m.BusinessHoliday, hid))
        audit(s, user, "holiday.deleted", "holiday", hid)


@router.get("/audit-logs")
def audit_logs(limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0),
               s=Depends(get_db), user=Depends(admin)):
    return [dict(id=a.id, actor_id=a.actor_id, action=a.action, entity=a.entity,
                 entity_id=a.entity_id, detail=a.detail, created_at=a.created_at)
            for a in s.scalars(select(m.AuditLog).order_by(m.AuditLog.id.desc())
                               .limit(limit).offset(offset))]


@router.post("/admin/reset")
def reset(data: sc.Reset, request: Request, user=Depends(admin)):
    seed(request.app.state.engine, reset=True)
    with tx(request) as s:
        s.add(m.AuditLog(action="data.reset", entity="system", detail=f"by {user.email}"))
    return {"status": "reset"}
