import hashlib
import hmac
import logging
import os
import re
import secrets
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import httpx
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from .database import Base, SessionLocal, engine
from .mailer import send_admin_invitation_email, send_password_reset_email
from .models import AdminAccessRequest, AdminInvitation, BidderInvitation, Job, User
from .scraper import (
    MAX_MANUAL_JOB_URLS,
    SCRAPED_JOB_SOURCES,
    scrape_manual_job_links,
    scrape_public_jobs,
)
from .security import (
    create_reset_token,
    create_token,
    decode_reset_token,
    decode_token,
    hash_password,
    verify_password,
)


UPLOAD_DIR = Path(
    os.getenv("UPLOAD_DIR") or Path(__file__).resolve().parents[1] / "uploads"
).resolve()
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
INVITATION_TTL_DAYS = 7
logger = logging.getLogger(__name__)
_refresh_stop = threading.Event()
_refresh_thread: threading.Thread | None = None

app = FastAPI(title="BidTitans API", version="1.0.0")
origins = [origin.strip() for origin in os.getenv("FRONTEND_ORIGINS", "http://localhost:5173").split(",") if origin.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
bearer = HTTPBearer(auto_error=False)


class Signup(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class AdminAccessRequestCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr


class AdminInvitationCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr


class AdminInvitationAccept(BaseModel):
    token: str = Field(min_length=20, max_length=128)
    password: str = Field(min_length=8, max_length=128)


class GoogleLogin(BaseModel):
    credential: str = Field(min_length=20, max_length=8192)


class BidderInvitationCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    titles: str = Field(default="", max_length=1000)
    minSalary: float = Field(default=0, ge=0)
    location: str = Field(default="", max_length=200)
    skills: str = Field(default="", max_length=2000)
    profileData: dict
    password: str = Field(min_length=8, max_length=128)


class BidderInvitationReissue(BaseModel):
    password: str = Field(min_length=8, max_length=128)


class BidderInvitationAccept(BaseModel):
    token: str = Field(min_length=20, max_length=128)
    password: str | None = Field(default=None, min_length=8, max_length=128)


class Login(BaseModel):
    email: EmailStr
    password: str


class PasswordChange(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=128)


class ForgotPassword(BaseModel):
    email: EmailStr


class ResetPassword(BaseModel):
    token: str
    password: str = Field(min_length=8, max_length=128)


class JobPatch(BaseModel):
    assignedTo: str | None = None
    status: str | None = None


class Allocation(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=500)
    bidderId: str | None


class CannotApplyRequest(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=500)
    reason: str = Field(default="", max_length=2000)


class BidderUpdate(BaseModel):
    titles: str = Field(default="", max_length=1000)
    minSalary: float = Field(default=0, ge=0)
    location: str = Field(default="", max_length=200)
    skills: str = Field(default="", max_length=2000)
    profileData: dict | None = None
    password: str | None = Field(default=None, max_length=128)


class BidderCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    titles: str = Field(default="", max_length=1000)
    minSalary: float = Field(default=0, ge=0)
    location: str = Field(default="", max_length=200)
    skills: str = Field(default="", max_length=2000)
    profileData: dict | None = None


class ScrapeRequest(BaseModel):
    keywords: str = Field(default="", max_length=300)
    location: str = Field(default="", max_length=200)
    countryCode: str | None = Field(default=None, min_length=2, max_length=2, pattern=r"^[A-Za-z]{2}$")
    workplaceType: Literal["any", "remote", "hybrid", "onsite"] = "any"
    postedWithinDays: int = Field(default=1, ge=1, le=30)
    boardUrls: list[str] = Field(default_factory=list, max_length=20)


class ManualJobLinksRequest(BaseModel):
    urls: list[str] = Field(min_length=1, max_length=MAX_MANUAL_JOB_URLS)


def _update_jaabz_application_urls(db: Session, results: list[dict]) -> bool:
    listing_urls = {}
    for result in results:
        listing_url = result.pop("_jaabz_listing_url", None)
        if result.get("source") == "Jaabz" and listing_url:
            listing_urls[listing_url] = result["url"]
    if not listing_urls:
        return False

    existing_jobs = db.scalars(
        select(Job).where(
            Job.source == "Jaabz",
            Job.url.in_(listing_urls),
        )
    ).all()
    updated = False
    for job in existing_jobs:
        application_url = listing_urls[job.url]
        duplicate = db.scalar(
            select(Job.id).where(
                Job.source == "Jaabz",
                Job.url == application_url,
                Job.id != job.id,
            )
        )
        if duplicate is None and job.url != application_url:
            try:
                with db.begin_nested():
                    job.url = application_url
                    db.flush()
            except IntegrityError:
                continue
            updated = True
    return updated


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def public_user(user: User) -> dict:
    return {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "role": user.role,
        "titles": user.titles,
        "minSalary": user.min_salary,
        "location": user.location,
        "skills": user.skills,
        "profileData": user.profile_data or {},
    }


def authenticated_user(user: User, db: Session) -> dict:
    result = public_user(user)
    result["ownerEmail"] = (
        user.email
        if user.role == "admin"
        else db.scalar(select(User.email).where(User.role == "admin").limit(1))
    )
    return result


def detect_platform(url: str) -> str:
    u = (url or "").lower()
    if "lever.co" in u:
        return "Lever"
    if "greenhouse.io" in u:
        return "Greenhouse"
    if "workday" in u or "myworkdayjobs" in u:
        return "Workday"
    if "workable.com" in u:
        return "Workable"
    if "ashbyhq.com" in u:
        return "Ashby"
    if "smartrecruiters.com" in u:
        return "SmartRecruiters"
    if "jobvite.com" in u:
        return "Jobvite"
    if "icims.com" in u:
        return "iCIMS"
    return "Other / Unknown"


def public_job(job: Job) -> dict:
    proof = {
        "name": job.proof_name,
        "state": job.proof_state,
        "resumeDocumentId": job.proof_resume_document_id,
        "notes": job.proof_notes,
    } if job.proof_name else None
    return {
        "id": job.id,
        "externalId": job.external_id,
        "title": job.title,
        "company": job.company,
        "location": job.location,
        "remote": job.remote,
        "description": job.description,
        "salary": job.salary,
        "skills": job.skills or [],
        "source": job.source or "Manual",
        "platform": detect_platform(job.url),
        "applyUrl": job.url,
        "url": job.url,
        "assignedTo": job.assigned_to,
        "status": job.status,
        "cannotApplyReason": job.cannot_apply_reason,
        "resumeDownloadedAt": job.resume_downloaded_at.isoformat() if job.resume_downloaded_at else None,
        "proof": proof,
        "postedAt": job.posted_at.isoformat() if job.posted_at else None,
        "listingStatus": job.listing_status,
        "createdAt": job.created_at.isoformat() if job.created_at else None,
    }


def current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None:
        raise HTTPException(status_code=401, detail="Sign in required.")
    user = db.get(User, decode_token(credentials.credentials))
    if user is None:
        raise HTTPException(status_code=401, detail="Account no longer exists.")
    return user


def admin_user(user: User = Depends(current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Administrator access required.")
    return user


def _new_user(db: Session, name: str, email: str, password: str) -> User:
    name = name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Name cannot be blank.")
    if db.scalar(select(User.id).where(func.lower(User.email) == email.lower())):
        raise HTTPException(status_code=409, detail="An account with that email already exists.")
    connection = db.connection()
    if connection.dialect.name == "postgresql":
        connection.exec_driver_sql("SELECT pg_advisory_xact_lock(681234987)")
    count = db.scalar(select(func.count()).select_from(User)) or 0
    if count > 0:
        raise HTTPException(
            status_code=403,
            detail="Public registration is disabled. Accounts can only be created by an administrator.",
        )
    user = User(
        id=str(uuid.uuid4()),
        name=name,
        email=email.lower(),
        password_hash=hash_password(password),
        role="admin",
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _validate_bidder_profile(profile_data: dict) -> None:
    profile_skills = profile_data.get("skills")
    has_skills = (
        isinstance(profile_skills, list)
        and any(isinstance(skill, str) and skill.strip() for skill in profile_skills)
    ) or (
        isinstance(profile_skills, str)
        and any(skill.strip() for skill in profile_skills.split(","))
    )
    if (
        not str(profile_data.get("resumeHeadline") or "").strip()
        or not str(profile_data.get("summary") or "").strip()
        or not has_skills
    ):
        raise HTTPException(
            status_code=422,
            detail="Complete the bidder profile with a resume headline, professional summary, and at least one skill before creating the account.",
        )


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _invitation_expired(invitation: BidderInvitation, now: datetime) -> bool:
    return _as_utc(invitation.expires_at) <= _as_utc(now)


def _find_valid_invitation(db: Session, token: str, lock: bool = False) -> BidderInvitation:
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    query = select(BidderInvitation).where(BidderInvitation.token_hash == token_hash)
    if lock:
        query = query.with_for_update()
    invitation = db.scalar(query)
    if invitation is None or invitation.accepted_at or invitation.revoked_at:
        raise HTTPException(status_code=400, detail="This bidder invitation is invalid or has already been used.")
    if _invitation_expired(invitation, datetime.now(timezone.utc)):
        raise HTTPException(status_code=400, detail="This bidder invitation has expired. Ask the administrator for a new link.")
    return invitation


def _invitation_token(invitation_id: str) -> str:
    secret = os.getenv("JWT_SECRET", "")
    if len(secret) < 32:
        raise RuntimeError("JWT_SECRET must be set to at least 32 characters.")
    message = f"bidder-invitation:{invitation_id}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


def _admin_invitation_token(invitation_id: str) -> str:
    secret = os.getenv("JWT_SECRET", "")
    if len(secret) < 32:
        raise RuntimeError("JWT_SECRET must be set to at least 32 characters.")
    message = f"admin-invitation:{invitation_id}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


def _find_valid_admin_invitation(db: Session, token: str, lock: bool = False) -> AdminInvitation:
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    query = select(AdminInvitation).where(AdminInvitation.token_hash == token_hash)
    if lock:
        query = query.with_for_update()
    invitation = db.scalar(query)
    if invitation is None or invitation.accepted_at or invitation.revoked_at:
        raise HTTPException(status_code=400, detail="This administrator invitation is invalid or has already been used.")
    if _as_utc(invitation.expires_at) <= datetime.now(timezone.utc):
        raise HTTPException(status_code=400, detail="This administrator invitation has expired. Ask the administrator for a new link.")
    return invitation


def _create_admin_invitation(
    db: Session,
    admin: User,
    name: str,
    email: str,
) -> tuple[AdminInvitation, str]:
    name = name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Name cannot be blank.")
    email = email.strip().lower()
    if db.scalar(select(User.id).where(func.lower(User.email) == email)):
        raise HTTPException(status_code=409, detail="An account with that email already exists.")

    now = datetime.now(timezone.utc)
    for previous in db.scalars(
        select(AdminInvitation).where(
            func.lower(AdminInvitation.email) == email,
            AdminInvitation.accepted_at.is_(None),
            AdminInvitation.revoked_at.is_(None),
        )
    ).all():
        previous.revoked_at = now

    invitation_id = str(uuid.uuid4())
    token = _admin_invitation_token(invitation_id)
    invitation = AdminInvitation(
        id=invitation_id,
        token_hash=hashlib.sha256(token.encode("utf-8")).hexdigest(),
        created_by=admin.id,
        name=name,
        email=email,
        created_at=now,
        expires_at=now + timedelta(days=INVITATION_TTL_DAYS),
    )
    db.add(invitation)
    return invitation, token


@app.on_event("startup")
def initialize_database():
    if len(os.getenv("JWT_SECRET", "")) < 32:
        raise RuntimeError("JWT_SECRET must be set to at least 32 characters.")
    Base.metadata.create_all(bind=engine)
    with engine.begin() as conn:
        if conn.dialect.name == "postgresql":
            conn.exec_driver_sql("ALTER TABLE users ADD COLUMN IF NOT EXISTS profile_data JSONB DEFAULT '{}'::jsonb;")
            conn.exec_driver_sql("ALTER TABLE users ADD COLUMN IF NOT EXISTS google_sub VARCHAR(255);")
            conn.exec_driver_sql("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_google_sub ON users (google_sub) WHERE google_sub IS NOT NULL;")
            conn.exec_driver_sql("ALTER TABLE bidder_invitations ADD COLUMN IF NOT EXISTS password_hash VARCHAR(256);")
            conn.exec_driver_sql("ALTER TABLE admin_access_requests ADD COLUMN IF NOT EXISTS status VARCHAR(20) NOT NULL DEFAULT 'pending';")
            conn.exec_driver_sql("ALTER TABLE admin_access_requests ADD COLUMN IF NOT EXISTS reviewed_at TIMESTAMPTZ;")
            conn.exec_driver_sql("ALTER TABLE admin_access_requests ADD COLUMN IF NOT EXISTS reviewed_by VARCHAR(36);")
            conn.exec_driver_sql("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ DEFAULT NOW();")
            conn.exec_driver_sql("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS posted_at TIMESTAMPTZ;")
            conn.exec_driver_sql("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS external_id VARCHAR(500) NOT NULL DEFAULT '';")
            conn.exec_driver_sql("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS location VARCHAR(300) NOT NULL DEFAULT '';")
            conn.exec_driver_sql("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS remote BOOLEAN NOT NULL DEFAULT FALSE;")
            conn.exec_driver_sql("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS description TEXT NOT NULL DEFAULT '';")
            conn.exec_driver_sql("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS listing_status VARCHAR(20) NOT NULL DEFAULT 'active';")
            conn.exec_driver_sql("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS last_seen_at TIMESTAMPTZ;")
            conn.exec_driver_sql("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS cannot_apply_reason TEXT;")
            conn.exec_driver_sql("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS proof_resume_document_id VARCHAR(120);")
            conn.exec_driver_sql("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS proof_notes TEXT;")
            conn.exec_driver_sql("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS resume_downloaded_at TIMESTAMPTZ;")
        elif conn.dialect.name == "sqlite":
            user_columns = {
                row[1] for row in conn.exec_driver_sql("PRAGMA table_info(users)").all()
            }
            if "google_sub" not in user_columns:
                conn.exec_driver_sql("ALTER TABLE users ADD COLUMN google_sub VARCHAR(255)")
            conn.exec_driver_sql(
                "CREATE UNIQUE INDEX IF NOT EXISTS ix_users_google_sub ON users (google_sub) WHERE google_sub IS NOT NULL"
            )
            columns = {
                row[1] for row in conn.exec_driver_sql("PRAGMA table_info(jobs)").all()
            }
            additions = {
                "external_id": "VARCHAR(500) NOT NULL DEFAULT ''",
                "location": "VARCHAR(300) NOT NULL DEFAULT ''",
                "remote": "BOOLEAN NOT NULL DEFAULT 0",
                "description": "TEXT NOT NULL DEFAULT ''",
                "listing_status": "VARCHAR(20) NOT NULL DEFAULT 'active'",
                "last_seen_at": "DATETIME",
            }
            for name, definition in additions.items():
                if name not in columns:
                    conn.exec_driver_sql(f"ALTER TABLE jobs ADD COLUMN {name} {definition}")
            invitation_columns = {
                row[1] for row in conn.exec_driver_sql("PRAGMA table_info(bidder_invitations)").all()
            }
            if "password_hash" not in invitation_columns:
                conn.exec_driver_sql(
                    "ALTER TABLE bidder_invitations ADD COLUMN password_hash VARCHAR(256)"
                )
            request_columns = {
                row[1] for row in conn.exec_driver_sql("PRAGMA table_info(admin_access_requests)").all()
            }
            request_additions = {
                "status": "VARCHAR(20) DEFAULT 'pending'",
                "reviewed_at": "DATETIME",
                "reviewed_by": "VARCHAR(36)",
            }
            for name, definition in request_additions.items():
                if name not in request_columns:
                    conn.exec_driver_sql(f"ALTER TABLE admin_access_requests ADD COLUMN {name} {definition}")
    with SessionLocal() as db:
        if db.scalar(select(func.count()).select_from(Job)) == 0:
            db.add_all([
                Job(title="Senior React Developer", company="Northwind Labs", salary="USD 85k to 100k", skills=["React", "TypeScript", "GraphQL"], source="LinkedIn", url="https://www.linkedin.com/jobs/?keywords=senior-react-developer"),
                Job(title="Frontend Engineer", company="Brightpath Health", salary="USD 70k to 90k", skills=["React", "Next.js"], source="Indeed", url="https://www.indeed.com/"),
                Job(title="Flutter Mobile Developer", company="Kora Payments", salary="USD 60k to 75k", skills=["Flutter", "Dart"], source="Wellfound", url="https://wellfound.com/jobs"),
                Job(title="Product Designer", company="Lumen Studio", salary="Not listed", skills=["Figma"], source="LinkedIn", url="https://www.linkedin.com/jobs/?keywords=product-designer"),
            ])
            db.commit()
    _start_scheduled_refresh()


def _start_scheduled_refresh():
    global _refresh_thread
    try:
        interval_minutes = int(os.getenv("JOB_REFRESH_INTERVAL_MINUTES", "360"))
    except ValueError as error:
        raise RuntimeError("JOB_REFRESH_INTERVAL_MINUTES must be an integer.") from error
    if interval_minutes == 0:
        return
    if not 1 <= interval_minutes <= 10080:
        raise RuntimeError("JOB_REFRESH_INTERVAL_MINUTES must be between 1 and 10080, or 0 to disable.")
    refresh_on_startup_value = os.getenv("JOB_REFRESH_ON_STARTUP", "false").strip().lower()
    if refresh_on_startup_value not in {"true", "false", "1", "0", "yes", "no"}:
        raise RuntimeError("JOB_REFRESH_ON_STARTUP must be true or false.")
    refresh_on_startup = refresh_on_startup_value in {"true", "1", "yes"}
    if _refresh_thread is not None and _refresh_thread.is_alive():
        return
    _refresh_stop.clear()
    _refresh_thread = threading.Thread(
        target=_scheduled_refresh_loop,
        args=(interval_minutes, refresh_on_startup),
        name="job-source-refresh",
        daemon=True,
    )
    _refresh_thread.start()


def _stop_scheduled_refresh():
    _refresh_stop.set()
    if _refresh_thread is not None and _refresh_thread.is_alive():
        _refresh_thread.join(timeout=5)


def _run_scheduled_refresh():
    keywords = os.getenv(
        "JOB_REFRESH_KEYWORDS",
        "full stack,fullstack,software engineer,web developer",
    )
    try:
        results, successful_sources = scrape_public_jobs(
            keywords,
            include_older=True,
            return_successful_sources=True,
        )
        with SessionLocal() as db:
            changed = _refresh_scraped_jobs(db, results, successful_sources)
        logger.info(
            "Scheduled job-source refresh completed: %d listings updated from %d sources.",
            len(changed),
            len(successful_sources),
        )
    except (RuntimeError, ValueError, SQLAlchemyError):
        logger.exception("Scheduled job-source refresh failed.")


def _scheduled_refresh_loop(interval_minutes: int, refresh_on_startup: bool = False):
    interval_seconds = interval_minutes * 60
    if refresh_on_startup:
        _run_scheduled_refresh()
    while not _refresh_stop.wait(interval_seconds):
        _run_scheduled_refresh()


@app.on_event("shutdown")
def shutdown_scheduled_refresh():
    _stop_scheduled_refresh()


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/auth/setup-status")
def admin_setup_status(db: Session = Depends(get_db)):
    account_count = db.scalar(select(func.count()).select_from(User)) or 0
    return {"available": account_count == 0}


@app.post("/api/auth/signup")
def signup(body: Signup, db: Session = Depends(get_db)):
    user = _new_user(db, body.name, str(body.email), body.password)
    return {"token": create_token(user.id), "user": public_user(user)}


@app.post("/api/auth/admin-access-requests", status_code=202)
def request_admin_access(body: AdminAccessRequestCreate, db: Session = Depends(get_db)):
    name = body.name.strip()
    email = str(body.email).strip().lower()
    if not name:
        raise HTTPException(status_code=422, detail="Name cannot be blank.")
    existing_user = db.scalar(select(User.id).where(func.lower(User.email) == email))
    existing_request = db.scalar(
        select(AdminAccessRequest).where(
            func.lower(AdminAccessRequest.email) == email,
            AdminAccessRequest.status == "pending",
        )
    )
    if not existing_user and not existing_request:
        db.add(AdminAccessRequest(
            id=str(uuid.uuid4()),
            name=name,
            email=email,
            status="pending",
            created_at=datetime.now(timezone.utc),
        ))
        db.commit()
    return {"message": "If eligible, your request is pending administrator approval."}


@app.get("/api/admin-access-requests")
def list_admin_access_requests(_: User = Depends(admin_user), db: Session = Depends(get_db)):
    requests = db.scalars(
        select(AdminAccessRequest)
        .where(AdminAccessRequest.status == "pending")
        .order_by(AdminAccessRequest.created_at.asc())
    ).all()
    return [{
        "id": item.id,
        "name": item.name,
        "email": item.email,
        "createdAt": _as_utc(item.created_at).isoformat(),
    } for item in requests]


@app.post("/api/admin-access-requests/{request_id}/approve", status_code=201)
def approve_admin_access_request(
    request_id: str,
    admin: User = Depends(admin_user),
    db: Session = Depends(get_db),
):
    access_request = db.get(AdminAccessRequest, request_id, with_for_update=True)
    if access_request is None or access_request.status != "pending":
        raise HTTPException(status_code=404, detail="Pending administrator access request not found.")
    if db.scalar(select(User.id).where(func.lower(User.email) == access_request.email.lower())):
        access_request.status = "rejected"
        access_request.reviewed_by = admin.id
        access_request.reviewed_at = datetime.now(timezone.utc)
        db.commit()
        raise HTTPException(status_code=409, detail="An account with this email already exists.")

    invitation, token = _create_admin_invitation(
        db,
        admin,
        access_request.name,
        access_request.email,
    )
    access_request.status = "approved"
    access_request.reviewed_by = admin.id
    access_request.reviewed_at = datetime.now(timezone.utc)
    db.commit()
    invitation_link = (
        f"{os.getenv('FRONTEND_URL', 'http://localhost:5173').rstrip('/')}"
        f"/accept-admin-invitation?token={token}"
    )
    email_sent = send_admin_invitation_email(
        invitation.email,
        invitation.name,
        invitation_link,
    )
    return {
        "id": invitation.id,
        "name": invitation.name,
        "email": invitation.email,
        "token": token,
        "expiresAt": _as_utc(invitation.expires_at).isoformat(),
        "emailSent": email_sent,
    }


@app.post("/api/admin-access-requests/{request_id}/reject", status_code=204)
def reject_admin_access_request(
    request_id: str,
    admin: User = Depends(admin_user),
    db: Session = Depends(get_db),
):
    access_request = db.get(AdminAccessRequest, request_id, with_for_update=True)
    if access_request is None or access_request.status != "pending":
        raise HTTPException(status_code=404, detail="Pending administrator access request not found.")
    access_request.status = "rejected"
    access_request.reviewed_by = admin.id
    access_request.reviewed_at = datetime.now(timezone.utc)
    db.commit()


@app.get("/api/admin-invitations")
def list_admin_invitations(_: User = Depends(admin_user), db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    invitations = db.scalars(
        select(AdminInvitation)
        .where(
            AdminInvitation.accepted_at.is_(None),
            AdminInvitation.revoked_at.is_(None),
        )
        .order_by(AdminInvitation.created_at.desc())
    ).all()
    result = []
    for invitation in invitations:
        token = _admin_invitation_token(invitation.id)
        valid_token = hmac.compare_digest(
            hashlib.sha256(token.encode("utf-8")).hexdigest(),
            invitation.token_hash,
        )
        expired = _as_utc(invitation.expires_at) <= _as_utc(now)
        result.append({
            "id": invitation.id,
            "name": invitation.name,
            "email": invitation.email,
            "expiresAt": _as_utc(invitation.expires_at).isoformat(),
            "expired": expired,
            "token": token if valid_token and not expired else None,
        })
    return result


@app.post("/api/admin-invitations", status_code=201)
def create_admin_invitation(
    body: AdminInvitationCreate,
    admin: User = Depends(admin_user),
    db: Session = Depends(get_db),
):
    invitation, token = _create_admin_invitation(
        db,
        admin,
        body.name,
        str(body.email),
    )
    db.commit()
    invitation_link = (
        f"{os.getenv('FRONTEND_URL', 'http://localhost:5173').rstrip('/')}"
        f"/accept-admin-invitation?token={token}"
    )
    email_sent = send_admin_invitation_email(
        invitation.email,
        invitation.name,
        invitation_link,
    )
    return {
        "id": invitation.id,
        "name": invitation.name,
        "email": invitation.email,
        "token": token,
        "expiresAt": _as_utc(invitation.expires_at).isoformat(),
        "emailSent": email_sent,
    }


@app.get("/api/auth/bidder-invitation")
def bidder_invitation_details(token: str, db: Session = Depends(get_db)):
    invitation = _find_valid_invitation(db, token)
    return {
        "name": invitation.name,
        "email": invitation.email,
        "expiresAt": _as_utc(invitation.expires_at).isoformat(),
        "passwordProvided": invitation.password_hash is not None,
    }


@app.post("/api/auth/accept-bidder-invitation")
def accept_bidder_invitation(body: BidderInvitationAccept, db: Session = Depends(get_db)):
    invitation = _find_valid_invitation(db, body.token, lock=True)
    if db.scalar(select(User.id).where(func.lower(User.email) == invitation.email.lower())):
        raise HTTPException(status_code=409, detail="An account with this email already exists. Contact the administrator.")
    password_hash = invitation.password_hash
    if password_hash is None:
        if body.password is None:
            raise HTTPException(status_code=422, detail="Enter a password to activate this legacy invitation.")
        password_hash = hash_password(body.password)

    user = User(
        id=str(uuid.uuid4()),
        name=invitation.name,
        email=invitation.email,
        password_hash=password_hash,
        role="bidder",
        titles=invitation.titles,
        min_salary=invitation.min_salary,
        location=invitation.location,
        skills=invitation.skills,
        profile_data=invitation.profile_data,
    )
    invitation.accepted_at = datetime.now(timezone.utc)
    db.add(user)
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(status_code=409, detail="This invitation could not be accepted because the account already exists.") from error
    db.refresh(user)
    return {"token": create_token(user.id), "user": authenticated_user(user, db)}


@app.get("/api/auth/admin-invitation")
def admin_invitation_details(token: str, db: Session = Depends(get_db)):
    invitation = _find_valid_admin_invitation(db, token)
    return {
        "name": invitation.name,
        "email": invitation.email,
        "expiresAt": _as_utc(invitation.expires_at).isoformat(),
    }


@app.post("/api/auth/accept-admin-invitation")
def accept_admin_invitation(body: AdminInvitationAccept, db: Session = Depends(get_db)):
    invitation = _find_valid_admin_invitation(db, body.token, lock=True)
    if db.scalar(select(User.id).where(func.lower(User.email) == invitation.email.lower())):
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    user = User(
        id=str(uuid.uuid4()),
        name=invitation.name,
        email=invitation.email,
        password_hash=hash_password(body.password),
        role="admin",
    )
    invitation.accepted_at = datetime.now(timezone.utc)
    db.add(user)
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(status_code=409, detail="This invitation could not be accepted because the account already exists.") from error
    db.refresh(user)
    return {"token": create_token(user.id), "user": authenticated_user(user, db)}


@app.post("/api/auth/login")
def login(body: Login, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(func.lower(User.email) == str(body.email).lower()))
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Email or password is incorrect.")
    return {"token": create_token(user.id), "user": authenticated_user(user, db)}


@app.post("/api/auth/google")
def google_login(body: GoogleLogin, db: Session = Depends(get_db)):
    client_id = os.getenv("GOOGLE_CLIENT_ID", "").strip()
    if not client_id:
        raise HTTPException(status_code=503, detail="Google Sign-In is not configured.")
    try:
        response = httpx.get(
            "https://oauth2.googleapis.com/tokeninfo",
            params={"id_token": body.credential},
            timeout=10,
        )
        response.raise_for_status()
        claims = response.json()
    except (httpx.HTTPError, ValueError) as error:
        logger.info("Google credential verification failed: %s", error)
        raise HTTPException(status_code=401, detail="Google sign-in could not be verified.") from error
    if not isinstance(claims, dict):
        raise HTTPException(status_code=401, detail="Google sign-in could not be verified.")
    try:
        expires_at = int(claims.get("exp", "0"))
    except (TypeError, ValueError):
        expires_at = 0
    if (
        claims.get("aud") != client_id
        or claims.get("iss") not in {"accounts.google.com", "https://accounts.google.com"}
        or str(claims.get("email_verified", "")).lower() != "true"
        or expires_at <= int(datetime.now(timezone.utc).timestamp())
        or not claims.get("email")
        or not claims.get("sub")
    ):
        raise HTTPException(status_code=401, detail="Google sign-in could not be verified.")

    user = db.scalar(
        select(User).where(func.lower(User.email) == str(claims["email"]).lower())
    )
    if user is None or user.role != "admin":
        raise HTTPException(status_code=403, detail="Google sign-in is available only for invited administrators.")
    linked_user = db.scalar(select(User).where(User.google_sub == str(claims["sub"])))
    if (user.google_sub and user.google_sub != str(claims["sub"])) or (
        linked_user is not None and linked_user.id != user.id
    ):
        raise HTTPException(status_code=403, detail="This Google account is linked to a different administrator.")
    if user.google_sub is None:
        user.google_sub = str(claims["sub"])
        db.commit()
    return {"token": create_token(user.id), "user": authenticated_user(user, db)}


@app.get("/api/auth/me")
def me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return authenticated_user(user, db)


@app.put("/api/auth/password", status_code=204)
def change_password(body: PasswordChange, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect.")
    user.password_hash = hash_password(body.new_password)
    db.commit()


@app.post("/api/auth/forgot-password")
def forgot_password(body: ForgotPassword, db: Session = Depends(get_db)):
    if (
        not os.getenv("SMTP_HOST", "").strip()
        and os.getenv("ALLOW_DEV_RESET_LINK", "false").strip().lower() not in {"true", "1", "yes"}
    ):
        raise HTTPException(
            status_code=503,
            detail="Password recovery email is not configured for this deployment.",
        )
    email_str = str(body.email).lower().strip()
    user = db.scalar(select(User).where(func.lower(User.email) == email_str))
    
    if user and user.role != "admin":
        raise HTTPException(
            status_code=403,
            detail="Password resets are only available for administrator accounts. Bidders must contact their administrator for credentials.",
        )

    dev_link = None
    if user and user.role == "admin":
        reset_token = create_reset_token(user.id, minutes=30)
        frontend_url = os.getenv("FRONTEND_URL", "http://localhost:5173").rstrip("/")
        reset_link = f"{frontend_url}/reset-password?token={reset_token}"
        email_sent = send_password_reset_email(user.email, user.name, reset_link)
        if os.getenv("SMTP_HOST") and not email_sent:
            raise HTTPException(
                status_code=503,
                detail="Could not send the recovery email. Check the email service configuration and try again.",
            )
        if not os.getenv("SMTP_HOST"):
            dev_link = reset_link

    return {
        "message": "If an administrator account with that email exists, a password reset link has been sent to your inbox.",
        "devLink": dev_link,
    }


@app.post("/api/auth/reset-password")
def reset_password(body: ResetPassword, db: Session = Depends(get_db)):
    user_id = decode_reset_token(body.token)
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=400, detail="User account no longer exists.")
    user.password_hash = hash_password(body.password)
    db.commit()
    return {"message": "Your password has been successfully reset. You can now sign in with your new password."}


@app.get("/api/jobs")
def list_jobs(
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    date: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
):
    from datetime import datetime, timedelta, timezone

    query = select(Job)
    if user.role != "admin":
        query = query.where(Job.assigned_to == user.id)
    if date:
        try:
            target = datetime.strptime(date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
            next_day = target + timedelta(days=1)
            query = query.where(Job.created_at >= target, Job.created_at < next_day)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid date format. Use YYYY-MM-DD.")
    if start_date:
        try:
            start = datetime.strptime(start_date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
            query = query.where(Job.created_at >= start)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid start_date format. Use YYYY-MM-DD.")
    if end_date:
        try:
            end = datetime.strptime(end_date, "%Y-%m-%d").replace(tzinfo=timezone.utc) + timedelta(days=1)
            query = query.where(Job.created_at < end)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid end_date format. Use YYYY-MM-DD.")
    return [public_job(job) for job in db.scalars(query.order_by(Job.id.desc())).all()]


@app.post("/api/jobs/cannot-apply")
def mark_jobs_cannot_apply(
    body: CannotApplyRequest,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    if user.role != "bidder":
        raise HTTPException(status_code=403, detail="Only bidders can update application status.")
    job_ids = set(body.ids)
    jobs = db.scalars(select(Job).where(Job.id.in_(job_ids))).all()
    if len(jobs) != len(job_ids):
        raise HTTPException(status_code=404, detail="One or more jobs were not found.")
    if any(job.assigned_to != user.id for job in jobs):
        raise HTTPException(status_code=403, detail="You can only update jobs assigned to you.")

    reason = body.reason.strip() or None
    for job in jobs:
        job.status = "cannot_apply"
        job.cannot_apply_reason = reason
    db.commit()
    return [public_job(job) for job in jobs]


@app.patch("/api/jobs/{job_id}")
def update_job(job_id: int, body: JobPatch, user: User = Depends(current_user), db: Session = Depends(get_db)):
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    changes = body.model_dump(exclude_unset=True)
    if user.role == "admin":
        if "assignedTo" in changes:
            bidder_id = changes["assignedTo"]
            if bidder_id is not None:
                bidder = db.get(User, bidder_id)
                if bidder is None or bidder.role != "bidder":
                    raise HTTPException(status_code=400, detail="Choose a valid bidder.")
            job.assigned_to = bidder_id
        if "status" in changes:
            raise HTTPException(status_code=400, detail="Administrators cannot update application status.")
    else:
        if job.assigned_to != user.id:
            raise HTTPException(status_code=403, detail="This job is not assigned to you.")
        if set(changes) != {"status"} or changes["status"] not in {"not_applied", "applied", "cannot_apply"}:
            raise HTTPException(status_code=400, detail="Invalid status update.")
        job.status = changes["status"]
        if changes["status"] != "cannot_apply":
            job.cannot_apply_reason = None
    db.commit()
    db.refresh(job)
    return public_job(job)


@app.post("/api/jobs/allocate")
def allocate_jobs(body: Allocation, _: User = Depends(admin_user), db: Session = Depends(get_db)):
    if body.bidderId is not None:
        bidder = db.get(User, body.bidderId)
        if bidder is None or bidder.role != "bidder":
            raise HTTPException(status_code=400, detail="Choose a valid bidder.")
    job_ids = set(body.ids)
    jobs = db.scalars(select(Job).where(Job.id.in_(job_ids))).all()
    if len(jobs) != len(job_ids):
        raise HTTPException(status_code=404, detail="One or more selected jobs were not found.")
    for job in jobs:
        job.assigned_to = body.bidderId
    db.commit()
    return [public_job(job) for job in jobs]


@app.post("/api/jobs/{job_id}/proof")
def upload_proof(
    job_id: int,
    file: UploadFile = File(...),
    resume_document_id: str | None = Form(default=None, max_length=120),
    notes: str = Form(default="", max_length=5000),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    if user.role != "bidder" or job.assigned_to != user.id:
        raise HTTPException(status_code=403, detail="This job is not assigned to you.")
    if file.content_type not in {"image/png", "image/jpeg", "image/webp", "image/gif"}:
        raise HTTPException(status_code=400, detail="Upload a PNG, JPEG, WebP, or GIF image.")
    content = file.file.read(10 * 1024 * 1024 + 1)
    if len(content) > 10 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Proof images must be 10 MB or smaller.")
    suffix = Path(file.filename or "").suffix.lower()
    name = f"{uuid.uuid4().hex}{suffix}"
    path = UPLOAD_DIR / name
    path.write_bytes(content)
    job.proof_name = Path(file.filename or "proof").name[:255]
    job.proof_path = str(path)
    job.proof_state = "pending"
    job.proof_resume_document_id = (resume_document_id or "").strip() or None
    job.proof_notes = notes.strip() or None
    job.status = "applied"
    db.commit()
    return public_job(job)


@app.post("/api/jobs/{job_id}/resume-download")
def record_resume_download(job_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    if user.role != "bidder" or job.assigned_to != user.id:
        raise HTTPException(status_code=403, detail="This job is not assigned to you.")
    job.resume_downloaded_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(job)
    return public_job(job)


@app.get("/api/jobs/{job_id}/proof")
def get_proof(job_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    job = db.get(Job, job_id)
    if job is None or job.proof_path is None:
        raise HTTPException(status_code=404, detail="Proof not found.")
    if user.role != "admin" and job.assigned_to != user.id:
        raise HTTPException(status_code=403, detail="This proof is not available to you.")
    path = Path(job.proof_path).resolve()
    if path.parent != UPLOAD_DIR or not path.is_file():
        raise HTTPException(status_code=404, detail="Proof file is missing.")
    return FileResponse(path, filename=job.proof_name)


@app.get("/api/bidders")
def list_bidders(_: User = Depends(admin_user), db: Session = Depends(get_db)):
    return [public_user(user) for user in db.scalars(select(User).where(User.role == "bidder").order_by(User.name)).all()]


@app.get("/api/bidder-invitations")
def list_bidder_invitations(_: User = Depends(admin_user), db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    invitations = db.scalars(
        select(BidderInvitation)
        .where(
            BidderInvitation.accepted_at.is_(None),
            BidderInvitation.revoked_at.is_(None),
        )
        .order_by(BidderInvitation.created_at.desc())
    ).all()
    result = []
    for invitation in invitations:
        token = _invitation_token(invitation.id)
        token_matches = hmac.compare_digest(
            hashlib.sha256(token.encode("utf-8")).hexdigest(),
            invitation.token_hash,
        )
        expired = _invitation_expired(invitation, now)
        result.append({
            "id": invitation.id,
            "name": invitation.name,
            "email": invitation.email,
            "expiresAt": _as_utc(invitation.expires_at).isoformat(),
            "expired": expired,
            "passwordProvided": invitation.password_hash is not None,
            "token": token if token_matches and not expired else None,
        })
    return result


@app.post("/api/bidder-invitations", status_code=201)
def create_bidder_invitation(
    body: BidderInvitationCreate,
    admin: User = Depends(admin_user),
    db: Session = Depends(get_db),
):
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Name cannot be blank.")
    email = str(body.email).lower()
    if db.scalar(select(User.id).where(func.lower(User.email) == email)):
        raise HTTPException(status_code=409, detail="An account with that email already exists.")
    _validate_bidder_profile(body.profileData)

    now = datetime.now(timezone.utc)
    previous_invitations = db.scalars(
        select(BidderInvitation).where(
            func.lower(BidderInvitation.email) == email,
            BidderInvitation.accepted_at.is_(None),
            BidderInvitation.revoked_at.is_(None),
        )
    ).all()
    for previous in previous_invitations:
        previous.revoked_at = now

    invitation_id = str(uuid.uuid4())
    token = _invitation_token(invitation_id)
    expires_at = now + timedelta(days=INVITATION_TTL_DAYS)
    invitation = BidderInvitation(
        id=invitation_id,
        token_hash=hashlib.sha256(token.encode("utf-8")).hexdigest(),
        password_hash=hash_password(body.password),
        created_by=admin.id,
        name=name,
        email=email,
        titles=body.titles,
        min_salary=body.minSalary,
        location=body.location,
        skills=body.skills,
        profile_data=body.profileData,
        created_at=now,
        expires_at=expires_at,
    )
    db.add(invitation)
    db.commit()
    return {"id": invitation_id, "token": token, "expiresAt": expires_at.isoformat()}


@app.post("/api/bidder-invitations/{invitation_id}/reissue", status_code=201)
def reissue_bidder_invitation(
    invitation_id: str,
    body: BidderInvitationReissue,
    admin: User = Depends(admin_user),
    db: Session = Depends(get_db),
):
    previous = db.get(BidderInvitation, invitation_id)
    if previous is None or previous.accepted_at or previous.revoked_at:
        raise HTTPException(status_code=404, detail="Pending bidder invitation not found.")
    if db.scalar(select(User.id).where(func.lower(User.email) == previous.email.lower())):
        raise HTTPException(status_code=409, detail="An account with this email already exists.")

    now = datetime.now(timezone.utc)
    previous.revoked_at = now
    new_id = str(uuid.uuid4())
    token = _invitation_token(new_id)
    expires_at = now + timedelta(days=INVITATION_TTL_DAYS)
    replacement = BidderInvitation(
        id=new_id,
        token_hash=hashlib.sha256(token.encode("utf-8")).hexdigest(),
        password_hash=hash_password(body.password),
        created_by=admin.id,
        name=previous.name,
        email=previous.email,
        titles=previous.titles,
        min_salary=previous.min_salary,
        location=previous.location,
        skills=previous.skills,
        profile_data=previous.profile_data,
        created_at=now,
        expires_at=expires_at,
    )
    db.add(replacement)
    db.commit()
    return {"id": new_id, "token": token, "expiresAt": expires_at.isoformat()}


@app.post("/api/bidders", status_code=201)
def create_bidder(
    body: BidderCreate,
    _: User = Depends(admin_user),
    db: Session = Depends(get_db),
):
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Name cannot be blank.")
    if db.scalar(select(User.id).where(func.lower(User.email) == str(body.email).lower())):
        raise HTTPException(status_code=409, detail="An account with that email already exists.")

    profile_data = body.profileData or {}
    _validate_bidder_profile(profile_data)

    user = User(
        id=str(uuid.uuid4()),
        name=name,
        email=str(body.email).lower(),
        password_hash=hash_password(body.password),
        role="bidder",
        titles=body.titles,
        min_salary=body.minSalary,
        location=body.location,
        skills=body.skills,
        profile_data=profile_data,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return public_user(user)


@app.put("/api/bidders/{bidder_id}")
def update_bidder(
    bidder_id: str,
    body: BidderUpdate,
    _: User = Depends(admin_user),
    db: Session = Depends(get_db),
):
    bidder = db.get(User, bidder_id)
    if bidder is None or bidder.role != "bidder":
        raise HTTPException(status_code=404, detail="Bidder not found.")
    bidder.titles = body.titles
    bidder.min_salary = body.minSalary
    bidder.location = body.location
    bidder.skills = body.skills
    if body.profileData is not None:
        bidder.profile_data = body.profileData
        first = str(body.profileData.get("firstName") or "").strip()
        last = str(body.profileData.get("lastName") or "").strip()
        if first or last:
            bidder.name = f"{first} {last}".strip()
        if body.profileData.get("resumeHeadline"):
            bidder.titles = str(body.profileData["resumeHeadline"]).strip()
        if body.profileData.get("skills"):
            s = body.profileData["skills"]
            if isinstance(s, list):
                bidder.skills = ", ".join(str(item) for item in s)
            elif isinstance(s, str):
                bidder.skills = s
        if body.profileData.get("city") or body.profileData.get("state") or body.profileData.get("country"):
            loc_parts = [body.profileData.get("city"), body.profileData.get("state"), body.profileData.get("country")]
            bidder.location = ", ".join([p for p in loc_parts if p])
    if body.password and len(body.password.strip()) >= 8:
        bidder.password_hash = hash_password(body.password.strip())
    db.commit()
    db.refresh(bidder)
    return public_user(bidder)


@app.delete("/api/bidders/{bidder_id}")
def delete_bidder(
    bidder_id: str,
    _: User = Depends(admin_user),
    db: Session = Depends(get_db),
):
    bidder = db.get(User, bidder_id)
    if bidder is None or bidder.role != "bidder":
        raise HTTPException(status_code=404, detail="Bidder not found.")

    now = datetime.now(timezone.utc)
    for job in db.scalars(select(Job).where(Job.assigned_to == bidder_id)).all():
        job.assigned_to = None
    for invitation in db.scalars(
        select(BidderInvitation).where(
            func.lower(BidderInvitation.email) == bidder.email.lower(),
            BidderInvitation.accepted_at.is_(None),
            BidderInvitation.revoked_at.is_(None),
        )
    ).all():
        invitation.revoked_at = now

    db.delete(bidder)
    db.commit()
    return {"deleted": True}


@app.get("/api/proofs")
def list_proofs(_: User = Depends(admin_user), db: Session = Depends(get_db)):
    return [public_job(job) for job in db.scalars(select(Job).where(Job.proof_name.is_not(None)).order_by(Job.id.desc())).all()]


@app.post("/api/jobs/{job_id}/review")
def review_proof(job_id: int, state: str = Form(...), _: User = Depends(admin_user), db: Session = Depends(get_db)):
    if state not in {"approved", "rejected"}:
        raise HTTPException(status_code=400, detail="State must be approved or rejected.")
    job = db.get(Job, job_id)
    if job is None or job.proof_name is None:
        raise HTTPException(status_code=404, detail="Proof not found.")
    if job.proof_state != "pending":
        raise HTTPException(status_code=409, detail="This proof has already been reviewed.")
    job.proof_state = state
    db.commit()
    return public_job(job)


@app.post("/api/scrape")
def scrape(
    body: ScrapeRequest,
    request: Request,
    _: User = Depends(admin_user),
    db: Session = Depends(get_db),
):
    keywords = body.keywords.strip()
    location = body.location.strip()
    board_urls = [url.strip() for url in body.boardUrls if url.strip()]
    if not keywords and not board_urls:
        raise HTTPException(status_code=422, detail="Enter search keywords or at least one ATS board URL.")
    try:
        results = scrape_public_jobs(
            keywords,
            board_urls,
            location=location,
            country_code=body.countryCode,
            workplace_type=body.workplaceType,
            posted_within_days=body.postedWithinDays,
            user_ip=request.client.host if request.client else None,
            user_agent=request.headers.get("user-agent", ""),
            referer=request.headers.get("referer", ""),
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error))
    except RuntimeError as error:
        raise HTTPException(status_code=502, detail=str(error))
    if not results:
        raise HTTPException(
            status_code=502,
            detail=f"No matching public listings posted in the selected {body.postedWithinDays}-day window were found. Listings without a verifiable posting date are excluded. Check the filters, source access messages, or try different keywords.",
        )
    _update_jaabz_application_urls(db, results)
    jobs = _upsert_scraped_jobs(db, results)
    if not jobs:
        raise HTTPException(status_code=409, detail="No new job listings were found.")
    return [public_job(job) for job in jobs]


@app.post("/api/admin/manual-job-links")
def import_manual_job_links(
    body: ManualJobLinksRequest,
    _: User = Depends(admin_user),
    db: Session = Depends(get_db),
):
    results, failures, stopped = scrape_manual_job_links(body.urls)
    added, duplicates = _upsert_manual_job_links(db, results)
    return {
        "added": [public_job(job) for job in added],
        "duplicates": [public_job(job) for job in duplicates],
        "failed": failures,
        "stopped": stopped,
    }


def _insert_scraped_jobs(db: Session, results: list[dict]) -> list[Job]:
    unique_results = list({
        (result["source"], result["url"]): result
        for result in results
    }.values())
    if not unique_results:
        db.commit()
        return []

    dialect = db.get_bind().dialect.name
    insert = {
        "postgresql": postgres_insert,
        "sqlite": sqlite_insert,
    }.get(dialect)
    if insert is None:
        jobs = []
        for result in unique_results:
            job = Job(**result)
            try:
                with db.begin_nested():
                    db.add(job)
                    db.flush()
            except IntegrityError:
                continue
            jobs.append(job)
        db.commit()
        return jobs

    statement = insert(Job).values(unique_results).on_conflict_do_nothing(
        index_elements=[Job.source, Job.url],
    ).returning(Job.id)
    inserted_ids = db.scalars(statement).all()
    db.commit()
    if not inserted_ids:
        return []
    return db.scalars(
        select(Job).where(Job.id.in_(inserted_ids)).order_by(Job.id)
    ).all()


def _apply_url_key(url: str) -> str:
    parsed = urlparse(str(url or "").strip())
    query = [
        (key, value)
        for key, value in parse_qsl(parsed.query, keep_blank_values=True)
        if not key.casefold().startswith("utm_")
        and key.casefold() not in {"ref", "source", "tracking"}
    ]
    return urlunparse((
        parsed.scheme.casefold(),
        parsed.netloc.casefold(),
        parsed.path.rstrip("/") or "/",
        "",
        urlencode(sorted(query)),
        "",
    ))


def _upsert_manual_job_links(db: Session, results: list[dict]) -> tuple[list[Job], list[Job]]:
    now = datetime.now(timezone.utc)
    existing_jobs = db.scalars(select(Job)).all()
    by_url = {_apply_url_key(job.url): job for job in existing_jobs}
    seen_urls = set()
    added = []
    duplicates = []
    persisted_fields = (
        "external_id",
        "title",
        "company",
        "location",
        "remote",
        "description",
        "salary",
        "skills",
        "source",
        "url",
        "posted_at",
    )
    for result in results:
        key = _apply_url_key(result["url"])
        if key in seen_urls or key in by_url:
            existing = by_url.get(key)
            if existing is not None:
                duplicates.append(existing)
            continue
        seen_urls.add(key)
        values = {field: result[field] for field in persisted_fields if field in result}
        job = Job(**values, last_seen_at=now, listing_status="active")
        db.add(job)
        db.flush()
        by_url[key] = job
        added.append(job)
    db.commit()
    return added, duplicates


def _job_name_key(company: str, title: str) -> tuple[str, str]:
    return (
        re.sub(r"\W+", " ", (company or "").casefold()).strip(),
        re.sub(r"\W+", " ", (title or "").casefold()).strip(),
    )


def _upsert_scraped_jobs(db: Session, results: list[dict]) -> list[Job]:
    now = datetime.now(timezone.utc)
    persisted_fields = (
        "external_id",
        "title",
        "company",
        "location",
        "remote",
        "description",
        "salary",
        "skills",
        "source",
        "url",
        "posted_at",
    )
    existing_jobs = db.scalars(select(Job)).all()
    by_url = {}
    by_name = {}
    for job in existing_jobs:
        if job.source not in SCRAPED_JOB_SOURCES:
            continue
        by_url.setdefault(_apply_url_key(job.url), job)
        by_name.setdefault(_job_name_key(job.company, job.title), job)

    seen_keys = set()
    changed = []
    for result in results:
        if not result.get("title") or not result.get("company") or not result.get("url"):
            continue
        url_key = _apply_url_key(result["url"])
        name_key = _job_name_key(result["company"], result["title"])
        dedupe_key = (url_key, name_key)
        if dedupe_key in seen_keys:
            continue
        seen_keys.add(dedupe_key)

        job = by_url.get(url_key) or by_name.get(name_key)
        values = {field: result[field] for field in persisted_fields if field in result}
        if not values.get("external_id"):
            url_digest = hashlib.sha256(str(result["url"]).encode("utf-8")).hexdigest()
            values["external_id"] = f"{result['source']}:{url_digest}"
        if job is None:
            job = Job(**values, last_seen_at=now, listing_status="active")
            db.add(job)
        else:
            for field, value in values.items():
                if field in {"location", "description", "posted_at"} and not value:
                    continue
                setattr(job, field, value)
            job.last_seen_at = now
            job.listing_status = "active"
        by_url[url_key] = job
        by_name[name_key] = job
        changed.append(job)

    db.commit()
    return changed


def _refresh_scraped_jobs(
    db: Session,
    results: list[dict],
    successful_sources: set[str],
    refreshed_at: datetime | None = None,
) -> list[Job]:
    refresh_time = refreshed_at or datetime.now(timezone.utc)
    changed = _upsert_scraped_jobs(db, results)
    if not successful_sources:
        return changed

    jobs = db.scalars(
        select(Job).where(Job.source.in_(successful_sources))
    ).all()
    for job in jobs:
        last_seen = _as_utc(job.last_seen_at) if job.last_seen_at else None
        if last_seen is None or last_seen < refresh_time:
            job.listing_status = "expired"
    db.commit()
    return changed


@app.get("/api/reports")
def reports(_: User = Depends(admin_user), db: Session = Depends(get_db)):
    bidders = db.scalars(select(User).where(User.role == "bidder").order_by(User.name)).all()
    jobs = db.scalars(select(Job)).all()
    return {
        "bidders": [public_user(bidder) for bidder in bidders],
        "jobs": [public_job(job) for job in jobs],
    }


@app.get("/api/reports/jobs-per-day")
def jobs_per_day(_: User = Depends(admin_user), db: Session = Depends(get_db)):
    from sqlalchemy import func

    day = func.date(Job.created_at)
    rows = db.execute(
        select(
            day.label("day"),
            func.count(Job.id).label("count"),
        )
        .where(Job.source.in_(SCRAPED_JOB_SOURCES))
        .group_by(day)
        .order_by(day.desc())
    ).all()
    return [{"day": str(r.day), "count": r.count} for r in rows]
