from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.audit import write_audit
from app.config import production_problems, settings
from app.database import engine, get_db
from app.dependencies import get_current_user, require_permission
from app.guard import Guard
from app.models import Country, Currency, Role, Tenant, TimeZone, User, UserRole, utc_now
from app.modules import (
    accounts, appointments, branches, customers, contact, dashboard, marketplace, messages, my, online, plans, platform, products,
    profile, recovery, reports, reviews, sales, schedule, services, sessions, settings as salon_settings, staff, taxes,
    team, whatsapp,
)
from app.modules.limits import Limit
from app.modules.signup import create_salon
from app.schemas import AdminLogin, GlobalConfigResponse, LoginRequest, TenantCreate, TokenResponse, UserResponse
from app.seed import seed_global_data
from app.security import create_access_token, hash_password, verify_nothing, verify_password


@asynccontextmanager
async def lifespan(_: FastAPI):
    if settings.environment == "production" and (problems := production_problems(settings)):
        raise RuntimeError("Not safe for the internet yet: " + "; ".join(problems))
    # Tables are created by "alembic upgrade head", which start-backend.ps1 runs first.
    with Session(engine) as db:
        seed_global_data(db)
        db.commit()
    if settings.message_worker:
        messages.start_worker()
    yield
    messages.stop_worker()


app = FastAPI(lifespan=lifespan, title=f"{settings.app_name} API", version="0.9.1",
              docs_url="/docs" if settings.api_docs else None, redoc_url=None,
              openapi_url="/openapi.json" if settings.api_docs else None)
login_limit = Limit(60, 300)
signup_limit = Limit(10, 3600)


app.add_middleware(Guard)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in settings.cors_origins.split(",")],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
for module in (
    sessions, team, dashboard, branches, taxes, services, products, plans, staff, customers, appointments, sales, reports,
    salon_settings, online, accounts, recovery, marketplace, profile, reviews, schedule, platform, my,
    whatsapp, contact,
):
    app.include_router(module.router, prefix="/api/v1")


@app.get("/")
def root():
    return {"name": app.title, "version": app.version, "status": "running", "docs": "/docs", "health": "/health"}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/health/ready")
def ready(db: Session = Depends(get_db)):
    """For a monitoring service: fails when the database cannot be reached."""
    try:
        db.execute(text("select 1"))
    except Exception:
        raise HTTPException(503, "The database cannot be reached") from None
    return {"status": "ready"}


@app.post("/api/v1/tenants", status_code=status.HTTP_201_CREATED, dependencies=[Depends(signup_limit)])
def register_tenant(payload: TenantCreate, request: Request, db: Session = Depends(get_db)):
    if not settings.allow_registration:
        raise HTTPException(status_code=403, detail="New salons are created by the server administrator")
    return create_salon(db, payload, request, verified=False)


@app.post("/api/v1/auth/login", response_model=TokenResponse, dependencies=[Depends(login_limit)])
def login(payload: LoginRequest, response: Response, db: Session = Depends(get_db)):
    attempt = (payload.tenant_slug, str(payload.email).lower())
    sessions.check_login_limit(attempt)
    tenant = db.query(Tenant).filter(Tenant.slug == payload.tenant_slug, Tenant.status == "active").first()
    if not tenant:
        verify_nothing(payload.password)
        sessions.record_failed_login(attempt)
        raise HTTPException(status_code=401, detail="The salon code, email or password is not correct")
    user = db.query(User).filter(
        User.tenant_id == tenant.id,
        User.email == str(payload.email).lower(),
        User.is_active.is_(True),
    ).first()
    if not user:
        verify_nothing(payload.password)
    if not user or not verify_password(payload.password, user.password_hash):
        sessions.record_failed_login(attempt)
        raise HTTPException(status_code=401, detail="The salon code, email or password is not correct")
    if recovery.must_verify(user):
        raise HTTPException(status_code=403, detail="Confirm your email address first. We sent you a link when you signed up.")
    sessions.clear_failed_logins(attempt)
    sessions.start_session(db, response, user)
    db.commit()
    return TokenResponse(access_token=create_access_token(user.id, tenant.id, sessions.role_names(db, user)))


@app.post("/api/v1/auth/admin-login", response_model=TokenResponse, dependencies=[Depends(login_limit)])
def admin_login(payload: AdminLogin, response: Response, db: Session = Depends(get_db)):
    """For the person who runs the whole system. No salon code, and only logins with the super_admin role."""
    attempt = ("system-admin", str(payload.email).lower())
    sessions.check_login_limit(attempt)
    found = db.query(User).join(UserRole, UserRole.user_id == User.id).join(Role, Role.id == UserRole.role_id).join(
        Tenant, Tenant.id == User.tenant_id).filter(
        Role.name == "super_admin", User.email == attempt[1], User.is_active.is_(True), Tenant.status == "active").all()
    if not found:
        verify_nothing(payload.password)
    user = next((u for u in found if verify_password(payload.password, u.password_hash)), None)
    if not user:
        sessions.record_failed_login(attempt)
        raise HTTPException(status_code=401, detail="The email or password is not correct")
    sessions.clear_failed_logins(attempt)
    sessions.start_session(db, response, user)
    write_audit(db, action="admin_login", entity="user", entity_id=user.id, tenant_id=user.tenant_id, user_id=user.id)
    db.commit()
    return TokenResponse(access_token=create_access_token(user.id, user.tenant_id, sessions.role_names(db, user)))


@app.get("/api/v1/me", response_model=UserResponse)
def me(user: User = Depends(get_current_user)):
    return user


@app.get("/api/v1/global-config", response_model=GlobalConfigResponse)
def tenant_global_config(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    tenant = db.get(Tenant, user.tenant_id)
    return GlobalConfigResponse(
        country_code=tenant.country_code,
        currency_code=tenant.currency_code,
        timezone_id=tenant.timezone_id,
    )


@app.get("/api/v1/audit")
def audit_logs(
    db: Session = Depends(get_db),
    user: User = Depends(require_permission("audit.read")),
):
    from app.models import AuditLog
    return db.query(AuditLog).filter(AuditLog.tenant_id == user.tenant_id).order_by(AuditLog.timestamp.desc()).limit(100).all()
