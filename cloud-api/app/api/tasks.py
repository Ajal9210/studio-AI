from datetime import datetime, timezone
import re
from typing import Any, Literal
from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.api.auth import _current_session, SESSION_COOKIE
from app.core.database import get_db
from app.models import CloudTask, Device

router = APIRouter(prefix="/tasks", tags=["cloud tasks"])
FORBIDDEN_OPTION_KEYS = {
    "file_path", "media_path", "absolute_path", "filename", "file_name",
    "media_bytes", "file_bytes", "binary", "thumbnail", "project_file",
}
LOCAL_PATH = re.compile(r"^(?:[A-Za-z]:[\\/]|\\\\|/(?:Users|home|mnt|Volumes)/)", re.IGNORECASE)


class TaskCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_type: Literal["creative_plan", "media_analysis", "storyboard", "script", "audio_analysis"]
    profile: str = Field(min_length=2, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")
    prompt: str = Field(default="", max_length=4000)
    device_id: str | None = Field(default=None, min_length=8, max_length=128)
    options: dict[str, Any] = Field(default_factory=dict)

    @field_validator("options")
    @classmethod
    def reject_local_media_references(cls, value: dict[str, Any]) -> dict[str, Any]:
        def walk(item: Any) -> None:
            if isinstance(item, dict):
                for key, child in item.items():
                    if str(key).lower() in FORBIDDEN_OPTION_KEYS:
                        raise ValueError("Local file and media references are not accepted.")
                    walk(child)
            elif isinstance(item, list):
                for child in item:
                    walk(child)
            elif isinstance(item, str) and LOCAL_PATH.match(item.strip()):
                raise ValueError("Local filesystem paths are not accepted.")
        walk(value)
        return value


def current_user(authorization: str | None, session_cookie: str | None, db: Session):
    _, user = _current_session(authorization, session_cookie, db)
    return user


def task_payload(task: CloudTask) -> dict:
    return {
        "id": task.id,
        "task_type": task.task_type,
        "profile": task.profile,
        "prompt": task.prompt,
        "options": task.options,
        "status": task.status,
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
    device = None
    if payload.device_id:
        device = db.scalar(select(Device).where(
            Device.user_id == user.id, Device.device_key == payload.device_id
        ))
        if device is None:
            raise HTTPException(status_code=404, detail="Device is not registered for this account.")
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
