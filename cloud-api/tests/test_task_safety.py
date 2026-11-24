from datetime import datetime, timezone
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api import tasks as tasks_api
from app.core.database import get_db
from app.models import Base, CloudTask, Device, User


@pytest.fixture()
def api():
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    Base.metadata.create_all(engine)
    db = TestingSession()

    user = User(email="owner@example.test", password_hash="test-hash")
    other_user = User(email="other@example.test", password_hash="test-hash")
    db.add_all([user, other_user])
    db.flush()
    device = Device(
        user_id=user.id,
        device_key="device-owner-0001",
        app_version="test",
        platform="windows",
        capabilities=[],
        state="ready",
    )
    other_device = Device(
        user_id=other_user.id,
        device_key="device-other-0001",
        app_version="test",
        platform="windows",
        capabilities=[],
        state="ready",
    )
    db.add_all([device, other_device])
    db.commit()

    app = FastAPI()
    app.include_router(tasks_api.router, prefix="/api/v1")

    def override_db():
        session = TestingSession()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_db

    def current_session(_authorization, _cookie, session):
        return None, session.get(User, user.id)

    original = tasks_api._current_session
    tasks_api._current_session = current_session
    try:
        with TestClient(app) as client:
            yield client, TestingSession, user.id, other_user.id, device.device_key, other_device.device_key
    finally:
        tasks_api._current_session = original
        db.close()
        engine.dispose()


def create_task(client, **overrides):
    payload = {
        "task_type": "creative_plan",
        "profile": "family_story",
        "prompt": "Create a short creative plan",
        "options": {},
    }
    payload.update(overrides)
    return client.post("/api/v1/tasks", json=payload)



def wedding_options(**overrides):
    options = {
        "event_documents": [{
            "schema": "studio-ai-wedding-events/1",
            "media_id": "media-001",
            "fps_num": 25,
            "fps_den": 1,
            "duration_frames": 1000,
            "observations": [{
                "event_id": "event-001",
                "media_id": "media-001",
                "label": "parents_interview",
                "state": "observed",
                "start_frame": 100,
                "end_frame": 200,
                "confidence": 0.96,
                "evidence": [{
                    "shot_id": "shot-001",
                    "modality": "visual",
                    "note_code": "event_context",
                }],
                "review_required": False,
            }],
        }],
        "shot_index": {"shot-001": ["media-001", 50, 250]},
    }
    options.update(overrides)
    return options


def create_wedding_task(client, **overrides):
    payload = {
        "task_type": "creative_plan",
        "profile": "wedding_cinematic",
        "prompt": "",
        "options": wedding_options(),
    }
    payload.update(overrides)
    return client.post("/api/v1/tasks", json=payload)


def test_wedding_task_accepts_only_structured_evidence_metadata(api):
    client, *_ = api
    response = create_wedding_task(client)
    assert response.status_code == 201
    assert response.json()["prompt"] == ""
    assert set(response.json()["options"]) == {"event_documents", "shot_index"}


@pytest.mark.parametrize(
    "overrides",
    [
        {"prompt": "Please edit my private wedding video"},
        {"options": wedding_options(private_note="personal details")},
        {"options": wedding_options(event_documents=[{
            **wedding_options()["event_documents"][0],
            "observations": [{
                **wedding_options()["event_documents"][0]["observations"][0],
                "evidence": [{"shot_id": "shot-001", "modality": "visual", "note_code": "john_smith"}],
            }],
        }])},
    ],
)
def test_wedding_task_rejects_free_text_and_unapproved_metadata(api, overrides):
    client, *_ = api
    response = create_wedding_task(client, **overrides)
    assert response.status_code == 422


@pytest.mark.parametrize(
    "shot_index",
    [
        {"shot-other": ["media-001", 50, 250]},
        {"shot-001": ["media-002", 50, 250]},
        {"shot-001": ["media-001", 250, 350]},
    ],
)
def test_wedding_task_rejects_unmatched_evidence_shot_index(api, shot_index):
    client, *_ = api
    options = wedding_options()
    options["shot_index"] = shot_index
    response = create_wedding_task(client, options=options)
    assert response.status_code == 422


def test_wedding_task_rejects_observation_with_unknown_fields(api):
    client, *_ = api
    options = wedding_options()
    options["event_documents"][0]["observations"][0]["transcript"] = "private speech"
    response = create_wedding_task(client, options=options)
    assert response.status_code == 422


def test_create_and_claim_unassigned_task_once(api):
    client, factory, user_id, _, device_key, _ = api
    created = create_task(client)
    assert created.status_code == 201
    task_id = created.json()["id"]

    claimed = client.post("/api/v1/tasks/claim", json={"device_id": device_key})
    assert claimed.status_code == 200
    assert claimed.json()["task"]["id"] == task_id
    assert claimed.json()["task"]["status"] == "running"

    second_claim = client.post("/api/v1/tasks/claim", json={"device_id": device_key})
    assert second_claim.status_code == 200
    assert second_claim.json()["task"] is None

    with factory() as db:
        task = db.get(CloudTask, task_id)
        assert task.user_id == user_id
        assert task.status == "running"


def test_claim_filters_to_explicit_supported_task_types(api):
    client, factory, user_id, _, device_key, _ = api
    script_id = create_task(client, task_type="script").json()["id"]
    media_id = create_task(client, task_type="media_analysis").json()["id"]

    response = client.post(
        "/api/v1/tasks/claim",
        json={"device_id": device_key, "supported_task_types": ["media_analysis"]},
    )
    assert response.status_code == 200
    assert response.json()["task"] is None

    with factory() as db:
        script = db.get(CloudTask, script_id)
        media = db.get(CloudTask, media_id)
        device = db.query(Device).filter_by(user_id=user_id, device_key=device_key).one()
        assert script.status == "queued"
        assert media.status == "queued"
        assert device.state == "ready"


def test_claim_supported_type_is_selected_without_blocking_older_unsupported_task(api):
    client, factory, _, _, device_key, _ = api
    unsupported_id = create_task(client, task_type="script").json()["id"]
    supported_id = create_task(client, task_type="creative_plan").json()["id"]

    response = client.post(
        "/api/v1/tasks/claim",
        json={"device_id": device_key, "supported_task_types": ["creative_plan"]},
    )
    assert response.status_code == 200
    assert response.json()["task"]["id"] == supported_id
    with factory() as db:
        assert db.get(CloudTask, unsupported_id).status == "queued"


def test_claim_supported_profile_is_selected_without_blocking_older_profile(api):
    client, factory, _, _, device_key, _ = api
    unsupported_id = create_task(client, profile="event_documentary").json()["id"]
    supported_id = create_task(client, profile="wedding_cinematic").json()["id"]

    response = client.post(
        "/api/v1/tasks/claim",
        json={
            "device_id": device_key,
            "supported_task_types": ["creative_plan"],
            "supported_profiles": ["wedding_cinematic"],
        },
    )
    assert response.status_code == 200
    assert response.json()["task"]["id"] == supported_id
    with factory() as db:
        assert db.get(CloudTask, unsupported_id).status == "queued"


@pytest.mark.parametrize(
    "supported_task_types",
    [[], ["unknown_task"], ["script", "script"]],
)
def test_claim_rejects_empty_unknown_or_duplicate_supported_types(api, supported_task_types):
    client, *_ = api
    response = client.post(
        "/api/v1/tasks/claim",
        json={"device_id": "device-owner-0001", "supported_task_types": supported_task_types},
    )
    assert response.status_code == 422


@pytest.mark.parametrize(
    "supported_profiles",
    [
        [],
        ["wedding_cinematic", "wedding_cinematic"],
        ["bad profile"],
        ["x"],
        ["a" * 65],
        [f"profile_{index}" for index in range(9)],
    ],
)
def test_claim_rejects_empty_duplicate_or_invalid_supported_profiles(api, supported_profiles):
    client, *_ = api
    response = client.post(
        "/api/v1/tasks/claim",
        json={"device_id": "device-owner-0001", "supported_profiles": supported_profiles},
    )
    assert response.status_code == 422


def test_claim_without_supported_profiles_preserves_profile_agnostic_behavior(api):
    client, *_ = api
    task_id = create_task(client, profile="event_documentary").json()["id"]
    response = client.post(
        "/api/v1/tasks/claim",
        json={"device_id": "device-owner-0001", "supported_task_types": ["creative_plan"]},
    )
    assert response.status_code == 200
    assert response.json()["task"]["id"] == task_id


def test_claim_without_supported_types_preserves_legacy_behavior(api):
    client, *_ = api
    task_id = create_task(client, task_type="script").json()["id"]
    response = client.post("/api/v1/tasks/claim", json={"device_id": "device-owner-0001"})
    assert response.status_code == 200
    assert response.json()["task"]["id"] == task_id


def test_claim_rejects_device_owned_by_another_user(api):
    client, _, _, _, _, other_device_key = api
    response = client.post("/api/v1/tasks/claim", json={"device_id": other_device_key})
    assert response.status_code == 404


@pytest.mark.parametrize(
    "options",
    [
        {"file_path": "C:\\Users\\person\\video.mp4"},
        {"nested": {"source_path": "/home/person/video.mp4"}},
        {"media": ["\\\\server\\share\\clip.mov"]},
    ],
)
def test_create_rejects_local_media_references(api, options):
    client, *_ = api
    response = create_task(client, options=options)
    assert response.status_code == 422


@pytest.mark.parametrize("prompt", ["C:\\Users\\person\\video.mp4", "/Users/person/clip.mov"])
def test_create_rejects_local_paths_in_prompt(api, prompt):
    client, *_ = api
    response = create_task(client, prompt=prompt)
    assert response.status_code == 422


def wedding_review_result(**overrides):
    result = {
        "schema": "studio-ai-wedding-story-plan/1",
        "scenario_id": "wedding_20_scene_montage",
        "classifier_status": "requires_external_validated_event_observations",
        "automatic_render_allowed": False,
        "auto_assign_confidence": 0.85,
        "assignments": [],
        "review_queue": [{
            "event_id": "event-001",
            "media_id": "media-001",
            "reason": "no_scene_mapping",
            "review_required": True,
        }],
        "scene_order": [
            "home_exterior", "parents_interviews", "couple_preparation_music",
            "groomsmen_preparation", "groom_groomsmen_cars", "arrival_at_bride_home",
            "brides_family", "bride_departure", "wedding_car_journey", "couple_portraits",
            "venue_exterior", "guest_arrivals", "couple_entrance", "reception_opening",
            "guests_at_tables", "congratulations", "games_and_dancing", "wedding_ending",
            "funny_moments", "end_credits",
        ],
        "source_policy": "read_only",
        "original_media_modified": False,
    }
    result.update(overrides)
    return result


def complete_wedding_task(client, device_key, result):
    task = create_wedding_task(client).json()
    claimed = client.post(
        "/api/v1/tasks/claim",
        json={
            "device_id": device_key,
            "supported_task_types": ["creative_plan"],
            "supported_profiles": ["wedding_cinematic"],
        },
    )
    assert claimed.status_code == 200
    assert claimed.json()["task"]["id"] == task["id"]
    return client.post(
        f"/api/v1/tasks/{task['id']}/complete",
        json={"device_id": device_key, "result": result},
    )


def test_wedding_task_completion_accepts_valid_review_only_plan(api):
    client, _, _, _, device_key, _ = api
    response = complete_wedding_task(client, device_key, wedding_review_result())
    assert response.status_code == 200
    assert response.json()["task"]["result"]["automatic_render_allowed"] is False


@pytest.mark.parametrize(
    "result",
    [
        wedding_review_result(automatic_render_allowed=True),
        wedding_review_result(scene_order=["home_exterior"]),
        wedding_review_result(original_media_modified=True),
        wedding_review_result(classifier_status="finished_without_evidence"),
        wedding_review_result(
            review_queue=[{
                "event_id": "event-001",
                "media_id": "media-001",
                "reason": "uncertain_or_below_auto_threshold",
                "review_required": False,
            }]
        ),
    ],
)
def test_wedding_task_completion_rejects_unsafe_review_plan(api, result):
    client, _, _, _, device_key, _ = api
    response = complete_wedding_task(client, device_key, result)
    assert response.status_code == 422


def test_wedding_task_completion_rejects_automatic_candidate_below_threshold(api):
    client, _, _, _, device_key, _ = api
    result = wedding_review_result(
        assignments=[{
            "event_id": "event-002",
            "media_id": "media-001",
            "scene_id": "parents_interviews",
            "label": "parents_interview",
            "start_frame": 100,
            "end_frame": 200,
            "confidence": 0.70,
            "evidence_shot_ids": ["shot-001"],
            "assignment": "automatic_candidate",
            "review_required": False,
        }],
        review_queue=[],
    )
    response = complete_wedding_task(client, device_key, result)
    assert response.status_code == 422


def test_complete_rejects_local_paths_and_large_metadata(api):
    client, *_ = api
    created = create_task(client)
    task_id = created.json()["id"]
    _, _, _, _, device_key, _ = api
    client.post("/api/v1/tasks/claim", json={"device_id": device_key})

    path_result = client.post(
        f"/api/v1/tasks/{task_id}/complete",
        json={"device_id": device_key, "result": {"output_path": "D:\\exports\\render.mp4"}},
    )
    assert path_result.status_code == 422

    oversized = client.post(
        f"/api/v1/tasks/{task_id}/complete",
        json={"device_id": device_key, "result": {"summary": "x" * (65 * 1024)}},
    )
    assert oversized.status_code == 422


def test_cancel_queued_task_is_terminal_and_idempotent(api):
    client, *_ = api
    task_id = create_task(client).json()["id"]

    cancelled = client.post(f"/api/v1/tasks/{task_id}/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["cancelled"] is True
    assert cancelled.json()["task"]["status"] == "cancelled"

    repeated = client.post(f"/api/v1/tasks/{task_id}/cancel")
    assert repeated.status_code == 200
    assert repeated.json()["cancelled"] is True
    assert repeated.json()["cancel_requested"] is False


def test_cancel_running_task_then_complete_acknowledges_cancel(api):
    client, *_ = api
    _, _, _, _, device_key, _ = api
    task_id = create_task(client).json()["id"]
    claim = client.post("/api/v1/tasks/claim", json={"device_id": device_key})
    assert claim.json()["task"]["id"] == task_id

    cancelled = client.post(f"/api/v1/tasks/{task_id}/cancel")
    assert cancelled.json()["cancel_requested"] is True
    assert cancelled.json()["task"]["status"] == "cancel_requested"

    completed = client.post(
        f"/api/v1/tasks/{task_id}/complete",
        json={"device_id": device_key, "result": {"summary": "should not be stored"}},
    )
    assert completed.status_code == 200
    assert completed.json()["completed"] is False
    assert completed.json()["task"]["status"] == "cancelled"
    assert completed.json()["task"]["result"] is None


def test_only_claiming_device_can_complete_task(api):
    client, *_ = api
    _, _, _, _, device_key, other_device_key = api
    task_id = create_task(client).json()["id"]
    client.post("/api/v1/tasks/claim", json={"device_id": device_key})

    response = client.post(
        f"/api/v1/tasks/{task_id}/complete",
        json={"device_id": other_device_key, "result": {"summary": "forbidden"}},
    )
    assert response.status_code == 404


def test_running_task_can_complete_with_metadata(api):
    client, *_ = api
    _, _, _, _, device_key, _ = api
    task_id = create_task(client).json()["id"]
    client.post("/api/v1/tasks/claim", json={"device_id": device_key})

    response = client.post(
        f"/api/v1/tasks/{task_id}/complete",
        json={"device_id": device_key, "result": {"summary": "done", "count": 3}},
    )
    assert response.status_code == 200
    assert response.json()["completed"] is True
    assert response.json()["task"]["status"] == "completed"
    assert response.json()["task"]["result"] == {"summary": "done", "count": 3}


def test_user_cannot_read_another_users_task(api):
    client, factory, _, other_user_id, _, _ = api
    other_task_id = str(uuid4())
    with factory() as db:
        db.add(CloudTask(
            id=other_task_id,
            user_id=other_user_id,
            task_type="creative_plan",
            profile="family_story",
            prompt="private",
            options={},
            status="queued",
        ))
        db.commit()

    response = client.get(f"/api/v1/tasks/{other_task_id}")
    assert response.status_code == 404


def test_busy_or_offline_device_cannot_claim(api):
    client, factory, user_id, _, device_key, _ = api
    with factory() as db:
        device = db.query(Device).filter_by(user_id=user_id, device_key=device_key).one()
        device.state = "offline"
        db.commit()
    create_task(client)
    response = client.post("/api/v1/tasks/claim", json={"device_id": device_key})
    assert response.status_code == 200
    assert response.json()["task"] is None


def test_device_returns_ready_after_completion(api):
    client, factory, user_id, _, device_key, _ = api
    task_id = create_task(client).json()["id"]
    claim = client.post("/api/v1/tasks/claim", json={"device_id": device_key})
    assert claim.json()["task"]["id"] == task_id
    with factory() as db:
        device = db.query(Device).filter_by(user_id=user_id, device_key=device_key).one()
        assert device.state == "busy"
    done = client.post(
        f"/api/v1/tasks/{task_id}/complete",
        json={"device_id": device_key, "result": {"summary": "finished"}},
    )
    assert done.status_code == 200
    with factory() as db:
        device = db.query(Device).filter_by(user_id=user_id, device_key=device_key).one()
        assert device.state == "ready"


def test_capability_required_for_media_analysis(api):
    client, factory, user_id, _, device_key, _ = api
    with factory() as db:
        device = db.query(Device).filter_by(user_id=user_id, device_key=device_key).one()
        device.capabilities = []
        db.commit()
    create_task(client, task_type="media_analysis")
    response = client.post("/api/v1/tasks/claim", json={"device_id": device_key})
    assert response.status_code == 200
    assert response.json()["task"] is None


def test_expired_lease_returns_task_to_queue(api):
    from datetime import timedelta

    client, factory, user_id, _, device_key, _ = api
    task_id = create_task(client).json()["id"]
    claim = client.post("/api/v1/tasks/claim", json={"device_id": device_key})
    assert claim.json()["task"]["id"] == task_id
    with factory() as db:
        task = db.get(CloudTask, task_id)
        task.lease_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()
    # The claim call recovers the expired lease and releases the device.
    next_claim = client.post("/api/v1/tasks/claim", json={"device_id": device_key})
    assert next_claim.status_code == 200
    assert next_claim.json()["task"]["id"] == task_id
