"""Strict data contracts for signed AI Editor update manifests."""

from __future__ import annotations

import re
from typing import Literal, Self
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

_VERSION_PATTERN = re.compile(r"^\d+\.\d+\.\d+$")
_COMPONENT_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{1,63}$")
_SHA256_PATTERN = re.compile(r"^[a-f0-9]{64}$")


class UpdateComponent(BaseModel):
    """One immutable, hash-pinned update artifact."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    component_id: str = Field(min_length=2, max_length=64)
    kind: Literal["application", "model", "profile", "asset"]
    version: str
    url: str = Field(min_length=12, max_length=2048)
    sha256: str
    size_bytes: int = Field(gt=0, le=2 * 1024 * 1024 * 1024)
    required: bool = False
    notes: str = Field(default="", max_length=500)

    @field_validator("component_id")
    @classmethod
    def validate_component_id(cls, value: str) -> str:
        if not _COMPONENT_PATTERN.fullmatch(value):
            raise ValueError("Invalid update component id.")
        return value

    @field_validator("version")
    @classmethod
    def validate_version(cls, value: str) -> str:
        if not _VERSION_PATTERN.fullmatch(value):
            raise ValueError("Update versions must use numeric major.minor.patch form.")
        return value

    @field_validator("sha256")
    @classmethod
    def validate_hash(cls, value: str) -> str:
        if not _SHA256_PATTERN.fullmatch(value):
            raise ValueError("Update artifact must have a lowercase SHA-256 hash.")
        return value

    @field_validator("url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        parsed = urlsplit(value)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
        ):
            raise ValueError("Update artifacts must use a credential-free HTTPS URL.")
        return value


class UpdateManifest(BaseModel):
    """Signed release manifest; no commands or scripts are accepted."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["ai-editor-update/1"] = Field(
        default="ai-editor-update/1", alias="schema"
    )
    channel: Literal["stable", "beta"] = "stable"
    version: str
    minimum_app_version: str
    published_at: int = Field(gt=0)
    components: tuple[UpdateComponent, ...] = ()

    @model_validator(mode="after")
    def validate_manifest(self) -> Self:
        for version in (self.version, self.minimum_app_version):
            if not _VERSION_PATTERN.fullmatch(version):
                raise ValueError("Manifest versions must use numeric major.minor.patch form.")
        ids = [component.component_id for component in self.components]
        if len(ids) != len(set(ids)):
            raise ValueError("Update component IDs must be unique.")
        return self


class UpdatePlan(BaseModel):
    """A verified update plan. Applying packages is deliberately separate."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    current_version: str
    target_version: str
    channel: Literal["stable", "beta"]
    app_update_available: bool
    component_updates: tuple[UpdateComponent, ...]
