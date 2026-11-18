from datetime import datetime, timedelta, timezone
import json
import re
from typing import Any, Literal

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import case, or_, select, update
from sqlalchemy.orm import Session

from app.api.auth import _current_session, SESSION_COOKIE
from app.core.database import get_db
from app.core.rate_limit import enforce_auth_rate_limit
from app.models import CloudTask, Device

router = APIRouter(prefix="/tasks", tags=["cloud tasks"])
FORBIDDEN_OPTION_KEYS = {
    "file_path", "media_path", "absolute_path", "filename", "file_name",
    "filepath", "media_bytes", "file_bytes", "binary", "thumbnail", "project_file",
    "source_path", "output_path", "local_path", "relative_path", "folder_path",
    "directory", "file_uri", "media_uri", "source_uri", "local_uri", "path",
}
SENSITIVE_KEY_SUFFIXES = (
    "_path", "_file", "_filename", "_uri", "_directory", "_folder", "_bytes",
)
LOCAL_PATH = re.compile(
    r"\bfile:|\\\\|(?<![A-Za-z0-9+.-])[A-Za-z]:[\\/]"
    r"|/(?:Users|home|mnt|Volumes|private|var|tmp|opt|root|srv|media)/"
    r"|(?<![A-Za-z0-9._])\.\.?[\\/]|(?<![A-Za-z0-9])[~][\\/]"
    r"|\.(?:mp4|m4v|mov|mts|mxf|avi|mkv|webm|wav|mp3|aac|flac|aiff|aif"
    r"|prproj|prtextstyle|aep|aepx|psd|png|jpe?g|tiff?|heic|heif|dng|cr2"
    r"|cr3|nef|arw|raf|braw|r3d|exr|dpx|prores)(?![A-Za-z0-9])",
    re.IGNORECASE,
)


def _normalize_metadata_key(key: object) -> str:
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", str(key).strip())
    return re.sub(r"[^a-z0-9]+", "_", spaced.lower()).strip("_")


def _is_forbidden_metadata_key(key: object) -> bool:
    normalized = _normalize_metadata_key(key)
    return normalized in FORBIDDEN_OPTION_KEYS or normalized.endswith(SENSITIVE_KEY_SUFFIXES)


MAX_RESULT_BYTES = 64 * 1024
WORKER_LEASE = timedelta(minutes=10)
REQUIRED_CAPABILITY = {
    "media_analysis": "media-analysis",
    "audio_analysis": "audio-analysis",
    "storyboard": "render-planning",
}


def _validate_metadata(value: Any) -> None:
    """Enforce bounded, finite JSON metadata and reject local media references."""
    import math

    def walk(item: Any, depth: int = 0) -> None:
        if depth > 8:
            raise ValueError("Task metadata nesting is too deep.")
        if isinstance(item, dict):
            if len(item) > 256:
                raise ValueError("Task metadata object has too many fields.")
            for key, child in item.items():
                if not isinstance(key, str) or len(key) > 128:
                    raise ValueError("Task metadata keys must be short strings.")
                if _is_forbidden_metadata_key(key):
                    raise ValueError("Local file and media references are not accepted.")
                walk(child, depth + 1)
        elif isinstance(item, list):
            if len(item) > 1000:
                raise ValueError("Task metadata list is too large.")
            for child in item:
                walk(child, depth + 1)
        elif isinstance(item, str):
            if len(item) > 16_384:
                raise ValueError("Task metadata text is too long.")
            if LOCAL_PATH.search(item.strip()):
                raise ValueError("Local filesystem paths are not accepted.")
        elif item is None or isinstance(item, (bool, int)):
            return
        elif isinstance(item, float):
            if not math.isfinite(item):
                raise ValueError("Task metadata numbers must be finite.")
        else:
            raise ValueError("Task metadata must contain JSON-compatible values.")

    walk(value)
    try:
        encoded = json.dumps(
            value, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise ValueError("Task metadata must be valid JSON.") from exc
    if len(encoded) > MAX_RESULT_BYTES:
        raise ValueError("Task metadata exceeds the 64 KB limit.")


class TaskCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_type: Literal["creative_plan", "media_analysis", "storyboard", "script", "audio_analysis"]
    profile: str = Field(min_length=2, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")
    prompt: str = Field(default="", max_length=4000)
    device_id: str | None = Field(default=None, min_length=8, max_length=128)
    options: dict[str, Any] = Field(default_factory=dict)

    @field_validator("prompt")
    @classmethod
    def reject_local_paths_in_prompt(cls, value: str) -> str:
        _validate_metadata({"prompt": value})
        return value

    @field_validator("options")
    @classmethod
    def reject_local_media_references(cls, value: dict[str, Any]) -> dict[str, Any]:
        _validate_metadata(value)
        return value


class TaskClaimRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    device_id: str = Field(min_length=8, max_length=128)
    supported_task_types: list[
        Literal["creative_plan", "media_analysis", "storyboard", "script", "audio_analysis"]
    ] | None = Field(default=None, min_length=1, max_length=5)

    @field_validator("supported_task_types")
    @classmethod
    def reject_duplicate_task_types(cls, value: list[str] | None) -> list[str] | None:
        if value is not None and len(value) != len(set(value)):
            raise ValueError("Supported task types must be unique.")
        return value


class TaskCompleteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    device_id: str = Field(min_length=8, max_length=128)
    result: dict[str, Any] = Field(default_factory=dict)

    @field_validator("result")
    @classmethod
    def validate_result_metadata(cls, value: dict[str, Any]) -> dict[str, Any]:
        _validate_metadata(value)
        try:
            encoded = json.dumps(
                value, ensure_ascii=False, separators=(",", ":"), allow_nan=False
            ).encode("utf-8")
        except (TypeError, ValueError) as exc:
            raise ValueError("Result must contain JSON metadata only.") from exc
        if len(encoded) > MAX_RESULT_BYTES:
            raise ValueError("Task result exceeds the 64 KB metadata limit.")
        return value


class TaskFailRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    device_id: str = Field(min_length=8, max_length=128)
    error: str = Field(min_length=1, max_length=1000)

    @field_validator("error")
    @classmethod
    def reject_local_paths_in_error(cls, value: str) -> str:
        _validate_metadata({"error": value})
        return value


def current_user(authorization: str | None, session_cookie: str | None, db: Session):
    _, user = _current_session(authorization, session_cookie, db)
    return user


def _owned_device(db: Session, user_id: str, device_key: str) -> Device:
    device = db.scalar(select(Device).where(
        Device.user_id == user_id, Device.device_key == device_key
    ))
    if device is None:
        raise HTTPException(status_code=404, detail="Device is not registered for this account.")
    return device


def _lease_is_active(task: CloudTask, now: datetime) -> bool:
    expires_at = task.lease_expires_at
    if expires_at is None:
        return False
    # SQLite may return naive datetimes even for timezone-aware columns.
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    return expires_at > now


def task_payload(task: CloudTask) -> dict:
    return {
        "id": task.id,
        "task_type": task.task_type,
        "profile": task.profile,
        "prompt": task.prompt,
        "options": task.options,
        "result": task.result,
        "status": task.status,
        "lease_expires_at": task.lease_expires_at,
        "created_at": task.created_at,
        "updated_at": task.updated_at,
    }


@router.post("", status_code=201)
def create_task(
    payload: TaskCreateRequest,
    authorization: str | None = Header(default=None),
    session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    db: Session = Depends(get_db),
):
    user = current_user(authorization, session_cookie, db)
    enforce_auth_rate_limit(db, "tasks.create", user.id, limit=60, window_seconds=60)
    device = _owned_device(db, user.id, payload.device_id) if payload.device_id else None
    task = CloudTask(
        user_id=user.id,
        device_id=device.id if device else None,
        task_type=payload.task_type,
        profile=payload.profile,
        prompt=payload.prompt,
        options=payload.options,
        status="queued",
    )
    db.add(task)
    db.commit()
    db.refresh(task)
    return task_payload(task)


@router.get("")
def list_tasks(
    limit: int = Query(default=20, ge=1, le=100),
    authorization: str | None = Header(default=None),
    session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    db: Session = Depends(get_db),
):
    user = current_user(authorization, session_cookie, db)
    tasks = db.scalars(select(CloudTask).where(
        CloudTask.user_id == user.id
    ).order_by(CloudTask.created_at.desc()).limit(limit)).all()
    return {"tasks": [task_payload(item) for item in tasks]}


@router.post("/claim")
def claim_task(
    payload: TaskClaimRequest,
    authorization: str | None = Header(default=None),
    session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    db: Session = Depends(get_db),
):
    """Reserve a ready device and atomically lease at most one compatible task."""
    user = current_user(authorization, session_cookie, db)
    now = datetime.now(timezone.utc)
    device = _owned_device(db, user.id, payload.device_id)

    # Recover expired work. Cancel requests are terminal; other tasks return to the queue.
    expired = db.scalars(select(CloudTask).where(
        CloudTask.user_id == user.id,
        CloudTask.status.in_(("running", "cancel_requested")),
        CloudTask.lease_expires_at.is_not(None),
        CloudTask.lease_expires_at <= now,
    )).all()
    for item in expired:
        previous_device_id = item.device_id
        item.status = "cancelled" if item.status == "cancel_requested" else "queued"
        item.device_id = None
        item.lease_expires_at = None
        item.updated_at = now
        if previous_device_id is not None:
            db.execute(update(Device).where(Device.id == previous_device_id).values(state="ready", last_seen_at=now))
        if previous_device_id == device.id:
            device.state = "ready"
    if expired:
        db.flush()

    # A device cannot claim again while it has an unexpired task.
    active = db.scalar(select(CloudTask.id).where(
        CloudTask.device_id == device.id,
        CloudTask.status.in_(("running", "cancel_requested")),
        CloudTask.lease_expires_at > now,
    ).limit(1))
    if active is not None or device.state != "ready":
        db.rollback()
        return {"task": None}

    reserved = db.execute(
        update(Device)
        .where(Device.id == device.id, Device.user_id == user.id, Device.state == "ready")
        .values(state="busy", last_seen_at=now)
    )
    if reserved.rowcount != 1:
        db.rollback()
        return {"task": None}

    candidates = db.scalars(select(CloudTask).where(
        CloudTask.user_id == user.id,
        or_(CloudTask.device_id == device.id, CloudTask.device_id.is_(None)),
        CloudTask.status == "queued",
    ).order_by(CloudTask.created_at.asc())).all()
    task = next((
        item for item in candidates
        if (
            (payload.supported_task_types is None or item.task_type in payload.supported_task_types)
            and (
                REQUIRED_CAPABILITY.get(item.task_type) is None
                or REQUIRED_CAPABILITY[item.task_type] in (device.capabilities or [])
            )
        )
    ), None)
    if task is None:
        db.execute(update(Device).where(Device.id == device.id).values(state="ready"))
        db.commit()
        return {"task": None}

    claimed = db.execute(
        update(CloudTask)
        .where(
            CloudTask.id == task.id,
            CloudTask.user_id == user.id,
            CloudTask.status == "queued",
            or_(CloudTask.device_id == device.id, CloudTask.device_id.is_(None)),
        )
        .values(
            device_id=device.id,
            status="running",
            lease_expires_at=now + WORKER_LEASE,
            updated_at=now,
        )
    )
    if claimed.rowcount != 1:
        db.rollback()
        return {"task": None}
    db.commit()
    refreshed = db.scalar(select(CloudTask).where(CloudTask.id == task.id))
    return {"task": task_payload(refreshed) if refreshed else None}


@router.post("/{task_id}/complete")
def complete_task(
    task_id: str,
    payload: TaskCompleteRequest,
    authorization: str | None = Header(default=None),
    session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    db: Session = Depends(get_db),
):
    user = current_user(authorization, session_cookie, db)
    device = _owned_device(db, user.id, payload.device_id)
    task = db.scalar(select(CloudTask).where(
        CloudTask.id == task_id, CloudTask.user_id == user.id, CloudTask.device_id == device.id
    ))
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found for this device.")
    if task.status == "cancel_requested":
        task.status = "cancelled"
        task.lease_expires_at = None
        task.updated_at = datetime.now(timezone.utc)
        db.execute(update(Device).where(Device.id == device.id).values(state="ready", last_seen_at=task.updated_at))
        db.commit()
        return {"completed": False, "task": task_payload(task)}
    if task.status != "running" or not _lease_is_active(task, datetime.now(timezone.utc)):
        raise HTTPException(status_code=409, detail="Task is not in an active lease.")
    task.result = payload.result
    task.status = "completed"
    task.lease_expires_at = None
    task.updated_at = datetime.now(timezone.utc)
    db.execute(update(Device).where(Device.id == device.id).values(state="ready", last_seen_at=task.updated_at))
    db.commit()
    db.refresh(task)
    return {"completed": True, "task": task_payload(task)}


@router.post("/{task_id}/fail")
def fail_task(
    task_id: str,
    payload: TaskFailRequest,
    authorization: str | None = Header(default=None),
    session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    db: Session = Depends(get_db),
):
    user = current_user(authorization, session_cookie, db)
    device = _owned_device(db, user.id, payload.device_id)
    task = db.scalar(select(CloudTask).where(
        CloudTask.id == task_id, CloudTask.user_id == user.id, CloudTask.device_id == device.id
    ))
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found for this device.")
    if task.status == "cancel_requested":
        task.status = "cancelled"
    elif task.status == "running" and _lease_is_active(task, datetime.now(timezone.utc)):
        task.status = "failed"
        task.result = {"error": payload.error}
    else:
        raise HTTPException(status_code=409, detail="Task is not in running state.")
    task.lease_expires_at = None
    task.updated_at = datetime.now(timezone.utc)
    db.execute(update(Device).where(Device.id == device.id).values(state="ready", last_seen_at=task.updated_at))
    db.commit()
    db.refresh(task)
    return {"failed": task.status == "failed", "task": task_payload(task)}


@router.get("/{task_id}")
def get_task(
    task_id: str,
    authorization: str | None = Header(default=None),
    session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    db: Session = Depends(get_db),
):
    user = current_user(authorization, session_cookie, db)
    task = db.scalar(select(CloudTask).where(
        CloudTask.id == task_id, CloudTask.user_id == user.id
    ))
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found.")
    return task_payload(task)


@router.post("/{task_id}/cancel")
def cancel_task(
    task_id: str,
    authorization: str | None = Header(default=None),
    session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    db: Session = Depends(get_db),
):
    user = current_user(authorization, session_cookie, db)
    task = db.scalar(select(CloudTask).where(
        CloudTask.id == task_id, CloudTask.user_id == user.id
    ))
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found.")
    db.execute(
        update(CloudTask)
        .where(
            CloudTask.id == task_id,
            CloudTask.user_id == user.id,
            CloudTask.status.in_(("queued", "running")),
        )
        .values(
            status=case(
                (CloudTask.status == "queued", "cancelled"),
                else_="cancel_requested",
            ),
            updated_at=datetime.now(timezone.utc),
        )
    )
    db.commit()
    db.refresh(task)
    return {
        "cancel_requested": task.status == "cancel_requested",
        "cancelled": task.status == "cancelled",
        "task": task_payload(task),
    }
