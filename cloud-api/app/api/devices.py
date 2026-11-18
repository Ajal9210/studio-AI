from datetime import datetime, timedelta, timezone
import re
from fastapi import APIRouter, Cookie, Depends, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.api.auth import _current_session, SESSION_COOKIE
from app.core.database import get_db
from app.core.rate_limit import enforce_auth_rate_limit
from app.models import CloudTask, Device

router = APIRouter(prefix="/devices", tags=["devices"])
ALLOWED_CAPABILITIES = {
    "media-analysis", "scene-detection", "audio-analysis", "premiere-bridge",
    "edl-export", "xml-export", "render-planning", "motion-design",
}


class DeviceRegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    device_id: str = Field(min_length=8, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")
    app_version: str = Field(min_length=1, max_length=32)
    platform: str = Field(min_length=1, max_length=32)
    capabilities: list[str] = Field(default_factory=list, max_length=32)


class DeviceHeartbeatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    device_id: str = Field(min_length=8, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")
    app_version: str = Field(min_length=1, max_length=32)
    state: str = Field(pattern=r"^(ready|busy|offline)$")


def current_user(authorization: str | None, session_cookie: str | None, db: Session):
    _, user = _current_session(authorization, session_cookie, db)
    return user


def device_payload(device: Device) -> dict:
    return {
        "device_id": device.device_key,
        "app_version": device.app_version,
        "platform": device.platform,
        "capabilities": device.capabilities,
        "state": device.state,
        "last_seen_at": device.last_seen_at,
    }


@router.post("/register")
def register_device(
    payload: DeviceRegisterRequest,
    authorization: str | None = Header(default=None),
    session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    db: Session = Depends(get_db),
):
    user = current_user(authorization, session_cookie, db)
    enforce_auth_rate_limit(db, "devices.heartbeat", user.id, limit=240, window_seconds=60)
    enforce_auth_rate_limit(db, "devices.register", user.id, limit=30, window_seconds=60)
    if sorted(set(payload.capabilities) - ALLOWED_CAPABILITIES):
        raise HTTPException(status_code=422, detail="Unsupported device capability.")
    device = db.scalar(select(Device).where(
        Device.user_id == user.id, Device.device_key == payload.device_id
    ))
    now = datetime.now(timezone.utc)
    if device is None:
        device = Device(user_id=user.id, device_key=payload.device_id)
        db.add(device)
    device.app_version = payload.app_version
    device.platform = payload.platform.lower()
    device.capabilities = sorted(set(payload.capabilities))
    db.flush()
    active_task = db.scalar(select(CloudTask).where(
        CloudTask.device_id == device.id,
        CloudTask.status.in_(("running", "cancel_requested")),
        CloudTask.lease_expires_at > now,
    ).limit(1))
    device.state = "busy" if active_task is not None else "ready"
    device.last_seen_at = now
    if active_task is not None:
        active_task.lease_expires_at = now + timedelta(minutes=10)
        active_task.updated_at = now
    db.commit()
    db.refresh(device)
    return {"registered": True, "device": device_payload(device)}


@router.post("/heartbeat")
def heartbeat(
    payload: DeviceHeartbeatRequest,
    authorization: str | None = Header(default=None),
    session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    db: Session = Depends(get_db),
):
    user = current_user(authorization, session_cookie, db)
    device = db.scalar(select(Device).where(
        Device.user_id == user.id, Device.device_key == payload.device_id
    ))
    if device is None:
        raise HTTPException(status_code=404, detail="Device is not registered for this account.")
    now = datetime.now(timezone.utc)
    active_task = db.scalar(select(CloudTask).where(
        CloudTask.device_id == device.id,
        CloudTask.status.in_(("running", "cancel_requested")),
        CloudTask.lease_expires_at > now,
    ).limit(1))
    device.app_version = payload.app_version
    device.state = "busy" if active_task is not None else payload.state
    device.last_seen_at = now
    if active_task is not None:
        active_task.lease_expires_at = now + timedelta(minutes=10)
        active_task.updated_at = now
    db.commit()
    return {"updated": True, "device": device_payload(device)}


@router.get("")
def list_devices(
    authorization: str | None = Header(default=None),
    session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    db: Session = Depends(get_db),
):
    user = current_user(authorization, session_cookie, db)
    devices = db.scalars(select(Device).where(
        Device.user_id == user.id
    ).order_by(Device.created_at.desc())).all()
    return {"devices": [device_payload(item) for item in devices]}
