from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.auth import SESSION_COOKIE, _current_session
from app.core.database import get_db
from app.models import AdminAuditEvent, CloudTask, Device, Subscription, User, ErrorReport

router = APIRouter(prefix="/admin", tags=["staff administration"])


def require_staff(
    authorization: str | None = Header(default=None),
    session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    db: Session = Depends(get_db),
) -> User:
    """Require verified staff or owner access for read-only operations and support triage."""
    _, user = _current_session(authorization, session_cookie, db)
    if user.role not in {"staff", "admin"}:
        raise HTTPException(status_code=403, detail="Staff access is required.")
    if user.email_verified_at is None:
        raise HTTPException(status_code=403, detail="Staff email verification is required.")
    return user


def _count(db: Session, model: type, *criteria) -> int:
    value = db.scalar(select(func.count()).select_from(model).where(*criteria))
    return int(value or 0)


def _record_access(
    db: Session,
    actor: User,
    action: str,
    *,
    target_type: str | None = None,
    details: dict | None = None,
) -> None:
    db.add(
        AdminAuditEvent(
            actor_user_id=actor.id,
            action=action,
            target_type=target_type,
            details=details or {},
        )
    )
    db.commit()


@router.get("/overview")
def overview(
    actor: User = Depends(require_staff),
    db: Session = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    online_cutoff = now - timedelta(minutes=5)
    payload = {
        "generated_at": now,
        "users": {
            "total": _count(db, User),
            "active": _count(db, User, User.is_active.is_(True)),
            "verified": _count(db, User, User.email_verified_at.is_not(None)),
            "staff": _count(db, User, User.role.in_(("staff", "admin"))),
        },
        "devices": {
            "total": _count(db, Device),
            "online": _count(db, Device, Device.last_seen_at >= online_cutoff),
            "ready": _count(db, Device, Device.state == "ready"),
            "busy": _count(db, Device, Device.state == "busy"),
        },
        "tasks": {
            "total": _count(db, CloudTask),
            "queued": _count(db, CloudTask, CloudTask.status == "queued"),
            "running": _count(db, CloudTask, CloudTask.status == "running"),
            "failed": _count(db, CloudTask, CloudTask.status == "failed"),
            "completed": _count(db, CloudTask, CloudTask.status == "completed"),
            "cancelled": _count(db, CloudTask, CloudTask.status == "cancelled"),
        },
        "subscriptions": {
            "total": _count(db, Subscription),
            "active": _count(db, Subscription, Subscription.status == "active"),
            "pending": _count(db, Subscription, Subscription.status == "pending"),
            "free": _count(db, Subscription, Subscription.status == "free"),
        },
    }
    _record_access(db, actor, "admin.overview.read")
    return payload


@router.get("/users")
def list_users(
    search: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=10000),
    actor: User = Depends(require_staff),
    db: Session = Depends(get_db),
):
    statement = select(User)
    if search and search.strip():
        term = f"%{search.strip()}%"
        statement = statement.where(
            or_(User.email.ilike(term), User.display_name.ilike(term))
        )
    total = int(db.scalar(select(func.count()).select_from(statement.subquery())) or 0)
    users = db.scalars(
        statement.order_by(User.created_at.desc()).offset(offset).limit(limit)
    ).all()
    _record_access(
        db, actor, "admin.users.list", target_type="user",
        details={"limit": limit, "offset": offset, "search_used": bool(search)},
    )
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "users": [
            {
                "id": item.id,
                "email": item.email,
                "display_name": item.display_name,
                "role": item.role,
                "is_active": item.is_active,
                "email_verified": item.email_verified_at is not None,
                "created_at": item.created_at,
            }
            for item in users
        ],
    }


@router.get("/devices")
def list_devices(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=10000),
    actor: User = Depends(require_staff),
    db: Session = Depends(get_db),
):
    total = _count(db, Device)
    devices = db.scalars(
        select(Device).order_by(Device.last_seen_at.desc()).offset(offset).limit(limit)
    ).all()
    _record_access(db, actor, "admin.devices.list", target_type="device",
                   details={"limit": limit, "offset": offset})
    return {
        "total": total,
        "devices": [
            {
                "id": item.id,
                "user_id": item.user_id,
                "device_id": item.device_key,
                "app_version": item.app_version,
                "platform": item.platform,
                "capabilities": item.capabilities,
                "state": item.state,
                "last_seen_at": item.last_seen_at,
                "created_at": item.created_at,
            }
            for item in devices
        ],
    }


@router.get("/tasks")
def list_tasks(
    status: str | None = Query(default=None, max_length=24),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=10000),
    actor: User = Depends(require_staff),
    db: Session = Depends(get_db),
):
    statement = select(CloudTask)
    if status:
        statement = statement.where(CloudTask.status == status)
    total = int(db.scalar(select(func.count()).select_from(statement.subquery())) or 0)
    tasks = db.scalars(
        statement.order_by(CloudTask.created_at.desc()).offset(offset).limit(limit)
    ).all()
    _record_access(db, actor, "admin.tasks.list", target_type="task",
                   details={"limit": limit, "offset": offset, "status_filter": bool(status)})
    # Deliberately omit prompts, options and results from staff task inventory.
    return {
        "total": total,
        "tasks": [
            {
                "id": item.id,
                "user_id": item.user_id,
                "device_id": item.device_id,
                "task_type": item.task_type,
                "profile": item.profile,
                "status": item.status,
                "lease_expires_at": item.lease_expires_at,
                "created_at": item.created_at,
                "updated_at": item.updated_at,
            }
            for item in tasks
        ],
    }


@router.get("/subscriptions")
def list_subscriptions(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=10000),
    actor: User = Depends(require_staff),
    db: Session = Depends(get_db),
):
    total = _count(db, Subscription)
    subscriptions = db.scalars(
        select(Subscription).order_by(Subscription.created_at.desc()).offset(offset).limit(limit)
    ).all()
    _record_access(db, actor, "admin.subscriptions.list", target_type="subscription",
                   details={"limit": limit, "offset": offset})
    return {
        "total": total,
        "subscriptions": [
            {
                "id": item.id,
                "user_id": item.user_id,
                "status": item.status,
                "plan_code": item.plan_code,
                "addon_count": item.addon_count,
                "current_period_end": item.current_period_end,
                "created_at": item.created_at,
            }
            for item in subscriptions
        ],
    }


@router.get("/audit")
def list_audit_events(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=10000),
    actor: User = Depends(require_staff),
    db: Session = Depends(get_db),
):
    total = _count(db, AdminAuditEvent)
    events = db.scalars(
        select(AdminAuditEvent).order_by(AdminAuditEvent.created_at.desc()).offset(offset).limit(limit)
    ).all()
    _record_access(db, actor, "admin.audit.read", target_type="audit",
                   details={"limit": limit, "offset": offset})
    return {
        "total": total,
        "events": [
            {
                "id": item.id,
                "actor_user_id": item.actor_user_id,
                "action": item.action,
                "target_type": item.target_type,
                "target_id": item.target_id,
                "details": item.details,
                "created_at": item.created_at,
            }
            for item in events
        ],
    }


@router.get("/errors")
def list_error_reports(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=10000),
    actor: User = Depends(require_staff),
    db: Session = Depends(get_db),
):
    total = _count(db, ErrorReport)
    items = db.scalars(
        select(ErrorReport).order_by(ErrorReport.created_at.desc()).offset(offset).limit(limit)
    ).all()
    _record_access(db, actor, "admin.errors.list", target_type="error_report",
                   details={"limit": limit, "offset": offset})
    return {"total": total, "reports": [{
        "id": item.id, "user_id": item.user_id, "app_version": item.app_version,
        "platform": item.platform, "error_code": item.error_code,
        "safe_message": item.safe_message, "action": item.action,
        "fingerprint": item.fingerprint, "created_at": item.created_at,
    } for item in items]}
