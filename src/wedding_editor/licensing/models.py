"""Validated licensing claims and local access decisions."""

from __future__ import annotations

from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

TRIAL_DURATION_SECONDS = 3 * 24 * 60 * 60
OFFLINE_PAID_GRACE_SECONDS = 3 * 24 * 60 * 60

LicensePlan = Literal["trial", "monthly", "yearly"]
LicenseState = Literal["active", "expired", "invalid", "device_mismatch", "not_activated"]


class LicenseClaims(BaseModel):
    """Server-signed entitlement claims bound to one account and installation."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["karimov-license/1"] = Field(
        default="karimov-license/1", alias="schema"
    )
    license_id: str = Field(min_length=8, max_length=80)
    account_id: str = Field(min_length=3, max_length=200)
    device_id: str = Field(min_length=8, max_length=128)
    plan: LicensePlan
    issued_at: int = Field(gt=0)
    expires_at: int = Field(gt=0)

    @model_validator(mode="after")
    def validate_period(self) -> Self:
        if self.expires_at <= self.issued_at:
            raise ValueError("License expiry must be later than issue time.")
        if self.plan == "trial" and self.expires_at - self.issued_at != TRIAL_DURATION_SECONDS:
            raise ValueError("A trial entitlement must be exactly three days.")
        return self


class LicenseDecision(BaseModel):
    """Access decision; project viewing is never blocked by subscription expiry."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    state: LicenseState
    reason: str
    plan: LicensePlan | None = None
    expires_at: int | None = None
    online_verified: bool = False
    can_open_projects: Literal[True] = True
    can_start_jobs: bool = False
    can_export: bool = False
