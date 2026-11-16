from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field, ConfigDict, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.auth import SESSION_COOKIE, _current_session
from app.api.admin import require_staff
from app.core.database import get_db
from app.models import SupportConversation, SupportMessage, User, AdminAuditEvent

router = APIRouter(prefix="/support", tags=["support"])


def current_user(
    authorization: str | None = Header(default=None),
    session_cookie: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    db: Session = Depends(get_db),
) -> User:
    _, user = _current_session(authorization, session_cookie, db)
    if user.role in {"staff", "admin"} and user.email_verified_at is None:
        raise HTTPException(status_code=403, detail="Verified staff or owner access is required.")
    return user


class ConversationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    subject: str = Field(min_length=3, max_length=120)
    message: str = Field(min_length=1, max_length=4000)

    @field_validator("subject", "message")
    @classmethod
    def strip_and_reject_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Maydon bo‘sh bo‘lmasligi kerak.")
        return cleaned


class MessageCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    body: str = Field(min_length=1, max_length=4000)

    @field_validator("body")
    @classmethod
    def strip_and_reject_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Xabar bo‘sh bo‘lmasligi kerak.")
        return cleaned


class StatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str = Field(pattern="^(open|in_progress|resolved)$")


def _conversation_payload(item: SupportConversation, user: User, db: Session) -> dict:
    last = db.scalar(select(SupportMessage).where(
        SupportMessage.conversation_id == item.id
    ).order_by(SupportMessage.created_at.desc()).limit(1))
    customer = db.get(User, item.user_id)
    return {
        "id": item.id,
        "user_id": item.user_id,
        "customer_email": customer.email if customer else None,
        "customer_name": customer.display_name if customer else None,
        "subject": item.subject,
        "status": item.status,
        "created_at": item.created_at,
        "updated_at": item.updated_at,
        "last_message": last.body[:180] if last else "",
        "last_message_at": last.created_at if last else item.created_at,
        "last_sender_is_owner": bool(last and (sender := db.get(User, last.sender_user_id)) and sender.role in {"staff", "admin"}),
    }


@router.post("/conversations", status_code=201)
def create_conversation(
    payload: ConversationCreate,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    conversation = SupportConversation(user_id=user.id, subject=payload.subject.strip())
    db.add(conversation)
    db.flush()
    db.add(SupportMessage(conversation_id=conversation.id, sender_user_id=user.id, body=payload.message.strip()))
    db.commit()
    db.refresh(conversation)
    return _conversation_payload(conversation, user, db)


@router.get("/conversations")
def list_conversations(
    status: str | None = Query(default=None, pattern="^(open|in_progress|resolved)$"),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=10000),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    statement = select(SupportConversation)
    if user.role not in {"staff", "admin"}:
        statement = statement.where(SupportConversation.user_id == user.id)
    if status:
        statement = statement.where(SupportConversation.status == status)
    total = int(db.scalar(select(func.count()).select_from(statement.subquery())) or 0)
    items = db.scalars(statement.order_by(SupportConversation.updated_at.desc()).offset(offset).limit(limit)).all()
    if user.role in {"staff", "admin"}:
        db.add(AdminAuditEvent(
            actor_user_id=user.id,
            action="admin.support.inbox.read",
            target_type="support_conversation",
            details={"limit": limit, "offset": offset, "status_filter": bool(status)},
        ))
        db.commit()
    return {"total": total, "conversations": [_conversation_payload(item, user, db) for item in items]}


@router.get("/conversations/{conversation_id}/messages")
def list_messages(
    conversation_id: str,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    conversation = db.get(SupportConversation, conversation_id)
    if not conversation:
        raise HTTPException(status_code=404, detail="Murojaat topilmadi.")
    if user.role not in {"staff", "admin"} and conversation.user_id != user.id:
        raise HTTPException(status_code=404, detail="Murojaat topilmadi.")
    messages = db.scalars(select(SupportMessage).where(
        SupportMessage.conversation_id == conversation_id
    ).order_by(SupportMessage.created_at.asc())).all()
    if user.role in {"staff", "admin"}:
        db.add(AdminAuditEvent(
            actor_user_id=user.id,
            action="admin.support.messages.read",
            target_type="support_conversation",
            target_id=conversation.id,
            details={},
        ))
        db.commit()
    return {"messages": [{
        "id": item.id,
        "sender_user_id": item.sender_user_id,
        "sender_role": (db.get(User, item.sender_user_id).role if db.get(User, item.sender_user_id) else "user"),
        "body": item.body,
        "created_at": item.created_at,
    } for item in messages]}


@router.post("/conversations/{conversation_id}/messages", status_code=201)
def send_message(
    conversation_id: str,
    payload: MessageCreate,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    conversation = db.get(SupportConversation, conversation_id)
    if not conversation or (user.role not in {"staff", "admin"} and conversation.user_id != user.id):
        raise HTTPException(status_code=404, detail="Murojaat topilmadi.")
    if conversation.status == "resolved" and user.role not in {"staff", "admin"}:
        raise HTTPException(status_code=409, detail="Yopilgan murojaatga yangi xabar yuborib bo‘lmaydi.")
    message = SupportMessage(conversation_id=conversation.id, sender_user_id=user.id, body=payload.body.strip())
    conversation.updated_at = datetime.now(timezone.utc)
    if user.role in {"staff", "admin"} and conversation.status == "open":
        conversation.status = "in_progress"
    db.add(message)
    if user.role in {"staff", "admin"}:
        db.add(AdminAuditEvent(actor_user_id=user.id, action="admin.support.reply", target_type="support_conversation", target_id=conversation.id, details={}))
    db.commit()
    db.refresh(message)
    return {"id": message.id, "sender_user_id": user.id, "sender_role": user.role, "body": message.body, "created_at": message.created_at}


@router.patch("/conversations/{conversation_id}/status")
def update_status(
    conversation_id: str,
    payload: StatusUpdate,
    staff: User = Depends(require_staff),
    db: Session = Depends(get_db),
):
    conversation = db.get(SupportConversation, conversation_id)
    if not conversation:
        raise HTTPException(status_code=404, detail="Murojaat topilmadi.")
    conversation.status = payload.status
    conversation.updated_at = datetime.now(timezone.utc)
    db.add(AdminAuditEvent(actor_user_id=staff.id, action="admin.support.status.update", target_type="support_conversation", target_id=conversation.id, details={"status": payload.status}))
    db.commit()
    return {"id": conversation.id, "status": conversation.status}
