from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import models as m
from app.main import create_app


class Api:
    def __init__(self, client):
        self.c = client
        self.users = client.get("/api/auth/demo-users").json()

    def auth(self, role=None, uid=None):
        uid = uid or next(u["id"] for u in self.users if u["role"] == role)
        token = self.c.post("/api/auth/login", json={"user_id": uid}).json()["token"]
        return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def api(tmp_path):
    with TestClient(create_app(f"sqlite:///{tmp_path / 'a.db'}")) as client:
        yield Api(client)


def new_booking(api):
    """Search then book, as a recruiter."""
    h = api.auth("recruiter")
    rnd = api.c.get("/api/requisitions", headers=h).json()[0]["rounds"][0]
    cand = api.c.post("/api/candidates", headers=h,
                      json={"name": "Test Person", "email": "t@x.io"}).json()["id"]
    today = m.utcnow().date()
    slots = api.c.get("/api/slots", headers=h, params={
        "round_id": rnd["id"], "candidate_id": cand,
        "date_from": str(today + timedelta(days=14)), "date_to": str(today + timedelta(days=25))}).json()
    body = {"candidate_id": cand, "round_id": rnd["id"],
            "panelist_id": slots[0]["panelist_id"], "start": slots[0]["start"]}
    res = api.c.post("/api/interviews", headers=h, json=body)
    assert res.status_code == 201, res.text
    return h, body, res.json(), slots


def test_auth_and_role_permissions(api):
    assert api.c.get("/api/dashboard").status_code == 401
    assert api.c.get("/api/dashboard", headers={"Authorization": "Bearer x.y"}).status_code == 401
    denied = {"recruiter": ["/api/users", "/api/audit-logs", "/api/reports/summary"],
              "panel_member": ["/api/users", "/api/panelists", "/api/candidates"],
              "ta_manager": ["/api/users", "/api/candidates"]}
    for role, paths in denied.items():
        for path in paths:
            assert api.c.get(path, headers=api.auth(role)).status_code == 403, (role, path)
    for role in ("admin", "ta_manager", "recruiter", "panel_member"):
        assert api.c.get("/api/dashboard", headers=api.auth(role)).status_code == 200
    for role in ("panel_member", "ta_manager", "admin"):
        assert api.c.post("/api/interviews", headers=api.auth(role), json={
            "candidate_id": 1, "round_id": 1, "panelist_id": 1,
            "start": "2030-01-07T10:00:00Z"}).status_code == 403


def test_access_code(api, monkeypatch):
    monkeypatch.setenv("DEMO_ACCESS_CODE", "open")
    assert api.c.post("/api/auth/login", json={"user_id": 1}).status_code == 401
    assert api.c.post("/api/auth/login", json={"user_id": 1, "access_code": "open"}).status_code == 200


def test_booking_accept_reschedule_cancel(api):
    h, body, it, slots = new_booking(api)
    assert it["status"] == "pending"
    panel = api.auth(uid=body["panelist_id"])
    assert any(n["interview_id"] == it["id"] for n in api.c.get("/api/notifications", headers=panel).json())
    dup = api.c.post("/api/interviews", headers=h, json=body)
    assert dup.status_code == 409 and "double_booking" in dup.json()["reasons"]
    url = f"/api/interviews/{it['id']}"
    other = next(u["id"] for u in api.users
                 if u["role"] == "panel_member" and u["id"] != body["panelist_id"])
    assert api.c.post(url + "/respond", headers=api.auth(uid=other),
                      json={"action": "accept"}).status_code == 403
    assert api.c.post(url + "/respond", headers=panel,
                      json={"action": "accept"}).json()["status"] == "accepted"
    assert any(n["kind"] == "accepted" for n in api.c.get("/api/notifications", headers=h).json())
    later = next(x for x in slots if x["panelist_id"] == body["panelist_id"]
                 and x["start"][:10] > body["start"][:10])
    moved = api.c.put(url + "/schedule", headers=h, json={"start": later["start"]}).json()
    assert (moved["status"], moved["start"]) == ("pending", later["start"])
    assert api.c.post(url + "/cancel", headers=h,
                      json={"reason": "Candidate withdrew"}).json()["status"] == "cancelled"
    assert api.c.post(url + "/cancel", headers=h, json={"reason": "again"}).status_code == 409
    assert api.c.put(url + "/schedule", headers=h, json={"start": later["start"]}).status_code == 409
    assert api.c.post("/api/interviews", headers=h,
                      json={**body, "start": later["start"]}).status_code == 201  # slot released


def test_reject_releases_slot(api):
    h, body, it, _ = new_booking(api)
    res = api.c.post(f"/api/interviews/{it['id']}/respond",
                     headers=api.auth(uid=body["panelist_id"]), json={"action": "reject"})
    assert res.json()["status"] == "rejected"
    assert api.c.post("/api/interviews", headers=h, json=body).status_code == 201


def test_feedback_and_reminders(api):
    items = api.c.get("/api/interviews", headers=api.auth("recruiter")).json()
    it = next(i for i in items if i["status"] == "completed" and not i["has_feedback"])
    panel = api.auth(uid=it["panelist"]["id"])
    kinds = [n["kind"] for n in api.c.get("/api/notifications", headers=panel).json()]
    assert kinds.count("feedback_pending") >= 1
    again = [n["kind"] for n in api.c.get("/api/notifications", headers=panel).json()]
    assert again == kinds  # reminders are not duplicated
    url = f"/api/interviews/{it['id']}/feedback"
    data = {"recommendation": "hire", "rating": 4, "comments": "Good"}
    assert api.c.post(url, headers=panel, json={**data, "rating": 9}).status_code == 422
    assert api.c.post(url, headers=panel, json=data).status_code == 201
    assert api.c.post(url, headers=panel, json=data).status_code == 409
    assert api.c.get(url, headers=api.auth("ta_manager")).json()["rating"] == 4


def test_availability_blocks_capacity(api):
    _, body, it, _ = new_booking(api)
    panel = api.auth(uid=body["panelist_id"])
    window = [{"weekday": 0, "start_time": "10:00", "end_time": "12:00"}]
    assert api.c.put("/api/me/availability", headers=panel, json=window).status_code == 200
    cal = api.c.get(f"/api/panelists/{body['panelist_id']}/calendar", headers=panel).json()
    assert len(cal["availability"]) == 1
    clash = {"start": it["start"], "end": it["end"]}
    assert api.c.post("/api/me/blocks", headers=panel, json=clash).status_code == 409
    free = {"start": "2031-01-06T10:00:00Z", "end": "2031-01-06T11:00:00Z"}
    bid = api.c.post("/api/me/blocks", headers=panel, json=free).json()["id"]
    assert api.c.delete(f"/api/me/blocks/{bid}", headers=panel).status_code == 204
    assert api.c.put("/api/me/capacity", headers=panel,
                     json={"daily_cap": 1, "weekly_cap": 3}).status_code == 200


def test_admin_crud_and_audit(api):
    h = api.auth("admin")
    kid = api.c.post("/api/skills", headers=h, json={"name": "Go", "technology": "Go"}).json()["id"]
    assert api.c.post("/api/skills", headers=h,
                      json={"name": "Go", "technology": "Go"}).status_code == 409
    user = {"name": "New P", "email": "np@x.io", "role": "panel_member"}
    uid = api.c.post("/api/users", headers=h, json=user).json()["id"]
    assert api.c.put(f"/api/panelists/{uid}", headers=h, json={
        "max_level": 3, "daily_cap": 2, "weekly_cap": 5, "timezone": "UTC",
        "skill_ids": [kid]}).status_code == 200
    assert api.c.delete(f"/api/skills/{kid}", headers=h).status_code == 409
    assert api.c.post("/api/panels", headers=h,
                      json={"name": "Go Panel", "member_ids": [uid]}).status_code == 201
    me = api.c.get("/api/auth/me", headers=h).json()
    assert api.c.put(f"/api/users/{me['id']}", headers=h,
                     json={**me, "role": "recruiter"}).status_code == 409
    rules = api.c.get("/api/rules", headers=h).json()
    assert api.c.put("/api/rules", headers=h, json={**rules, "sla_hours": 1}).status_code == 200
    day = api.c.post("/api/holidays", headers=h, json={"day": "2031-01-01", "name": "NY"}).json()
    assert api.c.delete(f"/api/holidays/{day['id']}", headers=h).status_code == 204
    assert api.c.post(f"/api/skills?kid={kid}", headers=h,
                      json={"name": "Rust", "technology": "Rust"}).json()["id"] != kid
    actions = {a["action"] for a in api.c.get("/api/audit-logs", headers=h).json()}
    assert {"skill.saved", "user.saved", "rules.updated", "holiday.deleted"} <= actions


def test_reports_match_database_and_reset(api):
    manager, admin = api.auth("ta_manager"), api.auth("admin")
    rep = api.c.get("/api/reports/summary", headers=manager).json()
    with api.c.app.state.Session() as s:
        statuses = list(s.scalars(select(m.Interview.status)))
    assert rep["kpis"]["total"] == len(statuses) == sum(rep["by_status"].values())
    assert rep["kpis"]["cancellation_rate"] == round(
        100 * statuses.count(m.Status.CANCELLED) / len(statuses), 1)
    assert sum(rep["by_technology"].values()) == len(statuses)
    assert "James Okafor" in rep["overloaded"]
    csv = api.c.get("/api/reports/interviews.csv", headers=manager)
    assert len(csv.text.strip().splitlines()) == len(statuses) + 1
    new_booking(api)
    assert api.c.post("/api/admin/reset", headers=api.auth("recruiter"),
                      json={"confirm": "RESET"}).status_code == 403
    assert api.c.post("/api/admin/reset", headers=admin, json={"confirm": "no"}).status_code == 422
    assert api.c.post("/api/admin/reset", headers=admin, json={"confirm": "RESET"}).status_code == 200
    assert api.c.get("/api/reports/summary", headers=manager).json()["kpis"]["total"] == len(statuses)
