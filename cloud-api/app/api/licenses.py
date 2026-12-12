from fastapi import APIRouter, Cookie, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.licensing import ELIGIBLE_FEATURES, build_capacity
from app.api.auth import _current_session
from app.models import Subscription, FeatureEntitlement

router = APIRouter(prefix="/licenses", tags=["licenses"])

class FeatureValidationRequest(BaseModel):
    addon_count: int = Field(default=0, ge=0, le=3)
    selected_features: list[str] = Field(default_factory=list, max_length=12)

class FeatureSelectionRequest(BaseModel):
    selected_features: list[str] = Field(default_factory=list, max_length=12)

def _account_subscription(db: Session, user_id: str):
    subscription = db.scalar(select(Subscription).where(
        Subscription.user_id == user_id
    ).order_by(Subscription.created_at.desc()))
    if not subscription:
        subscription = Subscription(user_id=user_id, status="free", plan_code="starter", addon_count=0)
        db.add(subscription)
        db.flush()
    return subscription

@router.get("/catalog")
def feature_catalog():
    return {"features": sorted(ELIGIBLE_FEATURES), "base_slots": 3, "slots_per_addon": 3, "maximum_slots": 12}

@router.post("/validate-selection")
def validate_selection(payload: FeatureValidationRequest):
    try:
        capacity = build_capacity(payload.addon_count, payload.selected_features)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "valid": True, "addon_count": capacity.addon_count, "slot_limit": capacity.slot_limit,
        "selected_count": len(capacity.selected_features),
        "selected_features": list(capacity.selected_features),
        "remaining_slots": capacity.slot_limit - len(capacity.selected_features),
    }

@router.get("/me")
def get_my_license(authorization: str | None = Header(default=None), session_cookie: str | None = Cookie(default=None, alias="vanta_session"), db: Session = Depends(get_db)):
    _, user = _current_session(authorization, session_cookie, db)
    subscription = _account_subscription(db, user.id)
    selected = db.scalars(select(FeatureEntitlement.feature_code).where(
        FeatureEntitlement.user_id == user.id, FeatureEntitlement.enabled.is_(True)
    )).all()
    capacity = build_capacity(subscription.addon_count, list(selected))
    db.commit()
    return {
        "plan_code": subscription.plan_code, "subscription_status": subscription.status,
        "addon_count": subscription.addon_count, "slot_limit": capacity.slot_limit,
        "selected_features": sorted(selected),
        "remaining_slots": capacity.slot_limit - len(selected),
    }

@router.put("/me")
def update_my_license(payload: FeatureSelectionRequest,
                      authorization: str | None = Header(default=None),
                      session_cookie: str | None = Cookie(default=None, alias="vanta_session"),
                      db: Session = Depends(get_db)):
    _, user = _current_session(authorization, session_cookie, db)
    subscription = _account_subscription(db, user.id)
    try:
        capacity = build_capacity(subscription.addon_count, payload.selected_features)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    existing = db.scalars(select(FeatureEntitlement).where(
        FeatureEntitlement.user_id == user.id
    )).all()
    by_code = {item.feature_code: item for item in existing}
    selected = set(capacity.selected_features)
    for item in existing:
        item.enabled = item.feature_code in selected
    for code in selected:
        if code not in by_code:
            db.add(FeatureEntitlement(user_id=user.id, feature_code=code, enabled=True))
    db.commit()
    return {
        "saved": True, "addon_count": subscription.addon_count,
        "slot_limit": capacity.slot_limit,
        "selected_features": sorted(selected),
        "remaining_slots": capacity.slot_limit - len(selected),
    }
