"""Run: uvicorn app.main:app --reload    API docs: /docs"""
import hmac
import os
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from . import models as m
from . import schemas as sc
from .api import admin, insights, interviews, panel
from .database import init_db, make_engine
from .deps import current_user, get_db, make_token
from .scheduling import SchedulingError
from .seed import seed


def create_app(url: str | None = None):
    @asynccontextmanager
    async def lifespan(app):
        app.state.engine = make_engine(url)
        app.state.Session = init_db(app.state.engine)
        with app.state.Session() as s:
            empty = s.scalar(select(m.User.id).limit(1)) is None
        if empty:
            seed(app.state.engine)
        yield
        app.state.engine.dispose()

    app = FastAPI(title="TA Interview Scheduler", lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_methods=["*"], allow_headers=["*"],
                       allow_origins=os.getenv("CORS_ORIGINS", "http://localhost:5173").split(","))

    @app.exception_handler(SchedulingError)
    def scheduling_error(_, exc):
        code = 404 if "not_found" in exc.reasons else 409
        return JSONResponse({"detail": "Cannot schedule", "reasons": exc.reasons}, code)

    @app.exception_handler(IntegrityError)
    def integrity_error(_, exc):
        return JSONResponse({"detail": "Duplicate value, or the record is still in use"}, 409)

    @app.get("/api/health")
    def health(s=Depends(get_db)):
        s.execute(text("SELECT 1"))
        return {"status": "ok"}

    @app.get("/api/auth/demo-users", response_model=list[sc.UserOut])
    def demo_users(s=Depends(get_db)):
        return s.scalars(select(m.User).where(m.User.is_active).order_by(m.User.role, m.User.id)).all()

    @app.post("/api/auth/login")
    def login(data: sc.Login, request: Request, s=Depends(get_db)):
        """Role switching = log in as another demo user. DEMO_ACCESS_CODE gates public hosting."""
        code = os.getenv("DEMO_ACCESS_CODE", "")
        if code and not hmac.compare_digest(code.encode(), data.access_code.encode()):
            raise HTTPException(401, "Wrong access code")
        user = s.get(m.User, data.user_id)
        if not user or not user.is_active:
            raise HTTPException(404, "User not found")
        return {"token": make_token(user.id), "user": sc.UserOut.model_validate(user)}

    @app.get("/api/auth/me", response_model=sc.UserOut)
    def me(user=Depends(current_user)):
        return user

    for module in (interviews, panel, admin, insights):
        app.include_router(module.router)
    return app


app = create_app()
