import csv
import io

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import select

from .. import models as m
from .. import reports, services
from ..deps import A, T, current_user, get_db, require

router = APIRouter(prefix="/api", tags=["dashboards and reports"])


@router.get("/dashboard")
def dashboard(s=Depends(get_db), user=Depends(current_user)):
    return reports.dashboard(s, user, m.utcnow())


@router.get("/reports/summary")
def summary(high: float = Query(80, ge=0, le=100), low: float = Query(30, ge=0, le=100),
            s=Depends(get_db), user=Depends(require(T, A))):
    return reports.summary(s, m.utcnow(), high, low)


def safe(v):
    """Stop spreadsheet apps treating a cell as a formula."""
    v = str(v)
    return "'" + v if v.startswith(("=", "+", "-", "@", "\t", "\r")) else v


@router.get("/reports/interviews.csv")
def export(s=Depends(get_db), user=Depends(require(T, A))):
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["id", "start_utc", "status", "candidate", "job", "round", "skill", "panelist",
                "recruiter", "feedback"])
    for i in services.views(s, s.scalars(select(m.Interview).order_by(m.Interview.start_at)).all()):
        w.writerow(map(safe, [i["id"], i["start"].isoformat(), i["status"].value,
                              i["candidate"]["name"], i["job_title"], i["round_name"], i["skill"],
                              i["panelist"]["name"], i["recruiter"]["name"], i["has_feedback"]]))
    return Response(out.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=interviews.csv"})
