from datetime import datetime, timezone
import json
import re
from typing import Any, Literal

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.api.auth import _current_session, SESSION_COOKIE
from app.core import ratelimit
from app.core.database import get_db
from app.models import CloudTask, Device

router = APIRouter(prefix="/tasks", tags=["cloud tasks"])

# Canonical metadata-only rules. Keep in sync with
# src/wedding_editor/cloud/connector.py and docs/cloud-connector-api-contract.md.
FORBIDDEN_OPTION_KEYS = {
    "file_path",
    "media_path",
    "absolute_path",
    "filename",
    "file_name",
    "filepath",
    "media_bytes",
    "file_bytes",
    "binary",
    "thumbnail",
    "project_file",
    "source_path",
    "output_path",
    "local_path",
    "relative_path",
    "folder_path",
    "directory",
    "file_uri",
    "media_uri",
    "source_uri",
    "local_uri",
    "path",
}
SENSITIVE_KEY_SUFFIXES = (
    "_path",
    "_file",
    "_filename",
    "_uri",
    "_directory",
    "_folder",
    "_bytes",
)
LOCAL_PATH = re.compile(
    r"\bfile:|\\\\|(?<![A-Za-z0-9+.-])[A-Za-z]:[\\/]"
    r"|/(?:Users|home|mnt|Volumes|private|var|tmp|opt|root|srv|media)/"
    r"|(?<![A-Za-z0-9._])\.\.?[\\/]|(?<![A-Za-z0-9])~[\\/]"
    r"|\.(?:mp4|m4v|mov|mts|mxf|avi|mkv|webm|wav|mp3|aac|flac|aiff|aif"
    r"|prproj|prtextstyle|aep|aepx|psd|png|jpe?g|tiff?|heic|heif|dng|cr2"
    r"|cr3|nef|arw|raf|braw|r3d|exr|dpx|prores)(?![A-Za-z0-9])",
    re.IGNORECASE,
)
MAX_RESULT_BYTES = 64 * 1024


def _normalize_metadata_key(key: object) -> str:
    """`filePath`/`FilePath`/`FILE_PATH` kabi kalitlarni `file_path` ga keltiradi."""
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", str(key).strip())
    return re.sub(r"[^a-z0-9]+", "_", spaced.lower()).strip("_")


def _is_forbidden_metadata_key(key: object) -> bool:
    normalized = _normalize_metadata_key(key)
    return normalized in FORBIDDEN_OPTION_KEYS or normalized.endswith(SENSITIVE_KEY_SUFFIXES)


def _validate_metadata(value: Any) -> None:
    def walk(item: Any) -> None:
        if isinstance(item, dict):
            for key, child in item.items():
                if _is_forbidden_metadata_key(key):
                    raise ValueError("Local file and media references are not accepted.")
                walk(child)
        elif isinstance(item, list):
            for child in item:
                walk(child)
        elif isinstance(item, str) and LOCAL_PATH.search(item.strip()):
            raise ValueError("Local filesystem paths are not accepted.")

    walk(value)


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


class TaskCompleteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    device_id: str = Field(min_length=8, max_length=128)
    result: dict[str, Any] = Field(default_factory=dict)

    @field_validator("result")
    @classmethod
    def validate_result_metadata(cls, value: dict[str, Any]) -> dict[str, Any]:
        _validate_metadata(value)
        try:
            encoded = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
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


def task_payload(task: CloudTask) -> dict:
    return {
        "id": task.id,
        "task_type": task.task_type,
        "profile": task.profile,
        "prompt": task.prompt,
        "options": task.options,
        "result": task.result,
        "status": task.status,
        "created_at": task.created_at,
        "updated_at": task.updated_at,
    }


@router.post(
    "",
    status_code=201,
    dependencies=[Depends(ratelimit.limiter("tasks.create", ratelimit.TASK_CREATION))],
)
def create_task(
    payload: TaskCreateRequest,
    authorization: str | None = Header(default=None),
    session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    db: Session = Depends(get_db),
):
    user = current_user(authorization, session_cookie, db)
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
    """Atomically claim one queued task assigned to this account's device."""
    user = current_user(authorization, session_cookie, db)
    device = _owned_device(db, user.id, payload.device_id)
    task = db.scalar(select(CloudTask).where(
        CloudTask.user_id == user.id,
        CloudTask.device_id == device.id,
        CloudTask.status == "queued",
    ).order_by(CloudTask.created_at.asc()).limit(1))
    if task is None:
        return {"task": None}
    now = datetime.now(timezone.utc)
    claimed = db.execute(
        update(CloudTask)
        .where(CloudTask.id == task.id, CloudTask.user_id == user.id, CloudTask.status == "queued")
        .values(status="running", updated_at=now)
    )
    db.commit()
    if claimed.rowcount != 1:
        return {"task": None}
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
        task.updated_at = datetime.now(timezone.utc)
        db.commit()
        return {"completed": False, "task": task_payload(task)}
    if task.status != "running":
        raise HTTPException(status_code=409, detail="Task is not in running state.")
    task.result = payload.result
    task.status = "completed"
    task.updated_at = datetime.now(timezone.utc)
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
    elif task.status == "running":
        task.status = "failed"
        task.result = {"error": payload.error}
    else:
        raise HTTPException(status_code=409, detail="Task is not in running state.")
    task.updated_at = datetime.now(timezone.utc)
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
    if task.status == "queued":
        task.status = "cancelled"
    elif task.status == "running":
        task.status = "cancel_requested"
    task.updated_at = datetime.now(timezone.utc)
    db.commit()
    return {"cancel_requested": True, "task": task_payload(task)}
