from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path

import pytest
from backend.updates.authority import sign_update_manifest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from wedding_editor.updater.manager import UpdateError, UpdateManager
from wedding_editor.updater.models import UpdateComponent, UpdateManifest
from wedding_editor.updater.verifier import UpdateManifestVerifier, UpdateVerificationError


class FakeResponse:
    def __init__(self, body: bytes) -> None:
        self._stream = io.BytesIO(body)
        self.headers = {"Content-Length": str(len(body))}

    def __enter__(self) -> FakeResponse:
        return self

    def __exit__(self, *_args: object) -> None:
        self._stream.close()

    def read(self, size: int = -1) -> bytes:
        return self._stream.read(size)


@pytest.fixture
def signing_pair() -> tuple[Ed25519PrivateKey, UpdateManifestVerifier]:
    private_key = Ed25519PrivateKey.generate()
    public_key = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return private_key, UpdateManifestVerifier({"updates-test": public_key})


def _component(data: bytes, *, component_id: str = "social-model") -> UpdateComponent:
    return UpdateComponent(
        component_id=component_id,
        kind="model",
        version="1.2.0",
        url="https://updates.example.test/social-model.pkg",
        sha256=hashlib.sha256(data).hexdigest(),
        size_bytes=len(data),
        required=False,
        notes="Virtual test package",
    )


def _manifest(component: UpdateComponent) -> UpdateManifest:
    return UpdateManifest(
        channel="stable",
        version="1.1.0",
        minimum_app_version="0.1.0",
        published_at=1_800_000_000,
        components=(component,),
    )


def test_signed_manifest_verifies_and_builds_update_plan(
    tmp_path: Path,
    signing_pair: tuple[Ed25519PrivateKey, UpdateManifestVerifier],
) -> None:
    private_key, verifier = signing_pair
    component = _component(b"model-binary")
    signed = sign_update_manifest(_manifest(component), private_key, key_id="updates-test")
    manager = UpdateManager(verifier, staging_root=tmp_path / "stage")
    plan = manager.check_for_updates(
        signed,
        current_version="0.1.0",
        installed_components={"social-model": "1.0.0"},
    )
    assert plan.app_update_available is True
    assert len(plan.component_updates) == 1
    assert plan.component_updates[0].component_id == "social-model"


def test_tampered_manifest_signature_is_rejected(
    signing_pair: tuple[Ed25519PrivateKey, UpdateManifestVerifier],
) -> None:
    private_key, verifier = signing_pair
    signed = sign_update_manifest(
        _manifest(_component(b"asset")),
        private_key,
        key_id="updates-test",
    )
    envelope = json.loads(signed)
    signature = envelope["signature"]
    envelope["signature"] = ("A" if signature[0] != "A" else "B") + signature[1:]
    with pytest.raises(UpdateVerificationError, match="signature"):
        verifier.verify(json.dumps(envelope))


def test_manifest_rejects_http_artifact_url() -> None:
    data = b"payload"
    with pytest.raises(ValueError, match="HTTPS"):
        UpdateComponent(
            component_id="bad-component",
            kind="asset",
            version="1.0.0",
            url="http://updates.example.test/file.pkg",
            sha256=hashlib.sha256(data).hexdigest(),
            size_bytes=len(data),
        )


def test_manifest_rejects_duplicate_component_ids() -> None:
    component = _component(b"data")
    with pytest.raises(ValueError, match="unique"):
        UpdateManifest(
            version="1.1.0",
            minimum_app_version="0.1.0",
            published_at=1_800_000_000,
            components=(component, component),
        )


def test_manifest_rejects_incompatible_minimum_version(
    tmp_path: Path,
    signing_pair: tuple[Ed25519PrivateKey, UpdateManifestVerifier],
) -> None:
    private_key, verifier = signing_pair
    component = _component(b"model")
    manifest = UpdateManifest(
        version="2.0.0",
        minimum_app_version="1.0.0",
        published_at=1_800_000_000,
        components=(component,),
    )
    signed = sign_update_manifest(manifest, private_key, key_id="updates-test")
    manager = UpdateManager(verifier, staging_root=tmp_path / "stage")
    with pytest.raises(UpdateError, match="minimum supported"):
        manager.check_for_updates(signed, current_version="0.1.0")


def test_manifest_can_update_models_without_application_update(
    tmp_path: Path,
    signing_pair: tuple[Ed25519PrivateKey, UpdateManifestVerifier],
) -> None:
    private_key, verifier = signing_pair
    component = _component(b"model")
    manifest = UpdateManifest(
        version="1.0.0",
        minimum_app_version="0.1.0",
        published_at=1_800_000_000,
        components=(component,),
    )
    signed = sign_update_manifest(manifest, private_key, key_id="updates-test")
    manager = UpdateManager(verifier, staging_root=tmp_path / "stage")
    plan = manager.check_for_updates(
        signed,
        current_version="1.0.0",
        installed_components={"social-model": "1.2.0"},
    )
    assert plan.app_update_available is False
    assert plan.component_updates == ()


def test_staging_download_verifies_size_hash_and_writes_only_package(
    tmp_path: Path,
) -> None:
    payload = b"verified-model-package"
    component = _component(payload)
    stage = tmp_path / "updates"

    def opener(_url: str, *, timeout: float) -> FakeResponse:
        assert timeout > 0
        return FakeResponse(payload)

    manager = UpdateManager(
        UpdateManifestVerifier(
            {
                "test-key": Ed25519PrivateKey.generate()
                .public_key()
                .public_bytes(
                    encoding=serialization.Encoding.Raw,
                    format=serialization.PublicFormat.Raw,
                )
            }
        ),
        staging_root=stage,
        opener=opener,
    )
    path = manager.stage_component(component)
    assert path.read_bytes() == payload
    assert path.parent == stage
    assert path.suffix == ".package"
    assert list(stage.iterdir()) == [path]


def test_staging_rejects_hash_mismatch_and_cleans_partial_file(tmp_path: Path) -> None:
    payload = b"xxxxxxxxxxxxxxxx"
    component = _component(b"expected-content")
    manager = UpdateManager(
        UpdateManifestVerifier(
            {
                "test-key": Ed25519PrivateKey.generate()
                .public_key()
                .public_bytes(
                    encoding=serialization.Encoding.Raw,
                    format=serialization.PublicFormat.Raw,
                )
            }
        ),
        staging_root=tmp_path / "stage",
        opener=lambda _url, **_kwargs: FakeResponse(payload),
    )
    with pytest.raises(UpdateError, match="SHA-256"):
        manager.stage_component(component)
    assert list((tmp_path / "stage").iterdir()) == []


def test_staging_rejects_content_length_mismatch(tmp_path: Path) -> None:
    payload = b"short"
    component = _component(b"longer payload")
    manager = UpdateManager(
        UpdateManifestVerifier(
            {
                "test-key": Ed25519PrivateKey.generate()
                .public_key()
                .public_bytes(
                    encoding=serialization.Encoding.Raw,
                    format=serialization.PublicFormat.Raw,
                )
            }
        ),
        staging_root=tmp_path / "stage",
        opener=lambda _url, **_kwargs: FakeResponse(payload),
    )
    with pytest.raises(UpdateError, match="size"):
        manager.stage_component(component)


def test_staging_root_cannot_overlap_protected_source_or_output(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    nested_stage = source / "updates"
    with pytest.raises(UpdateError, match="protected"):
        UpdateManager(
            UpdateManifestVerifier(
                {
                    "test-key": Ed25519PrivateKey.generate()
                    .public_key()
                    .public_bytes(
                        encoding=serialization.Encoding.Raw,
                        format=serialization.PublicFormat.Raw,
                    )
                }
            ),
            staging_root=nested_stage,
            protected_roots=(source,),
        )
    assert not nested_stage.exists()


def test_manifest_fetch_requires_https_and_caps_size(
    signing_pair: tuple[Ed25519PrivateKey, UpdateManifestVerifier],
    tmp_path: Path,
) -> None:
    _, verifier = signing_pair
    manager = UpdateManager(verifier, staging_root=tmp_path / "stage")
    with pytest.raises(UpdateError, match="HTTPS"):
        manager.fetch_manifest("http://updates.example.test/manifest.json")

    manager = UpdateManager(
        verifier,
        staging_root=tmp_path / "stage2",
        opener=lambda _url, **_kwargs: FakeResponse(b"x" * (128 * 1024 + 1)),
    )
    with pytest.raises(UpdateError, match="128 KB"):
        manager.fetch_manifest("https://updates.example.test/manifest.json")


def test_staged_file_is_reused_only_if_hash_matches(tmp_path: Path) -> None:
    payload = b"reuse-this"
    component = _component(payload)
    stage = tmp_path / "stage"
    manager = UpdateManager(
        UpdateManifestVerifier(
            {
                "test-key": Ed25519PrivateKey.generate()
                .public_key()
                .public_bytes(
                    encoding=serialization.Encoding.Raw,
                    format=serialization.PublicFormat.Raw,
                )
            }
        ),
        staging_root=stage,
        opener=lambda _url, **_kwargs: FakeResponse(payload),
    )
    first = manager.stage_component(component)
    second = manager.stage_component(component)
    assert first == second
    assert first.read_bytes() == payload
