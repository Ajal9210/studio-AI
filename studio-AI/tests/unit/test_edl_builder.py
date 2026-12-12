from __future__ import annotations

import pytest

from wedding_editor.analysis.edl_builder import build_edl
from wedding_editor.analysis.shots_io import ShotsDocument
from wedding_editor.core.errors import MediaError
from wedding_editor.core.models import EDLSchema, Shot


def _document(
    media_id: str = "media-a",
    *,
    fps_num: int = 50,
    fps_den: int = 1,
    shots: tuple[Shot, ...] | None = None,
    duration_frames: int = 100,
) -> ShotsDocument:
    selected_shots = shots or (
        Shot(id=f"{media_id}-shot-1", media_id=media_id, start_frame=0, end_frame=40),
        Shot(id=f"{media_id}-shot-2", media_id=media_id, start_frame=40, end_frame=duration_frames),
    )
    return ShotsDocument(
        media_id=media_id,
        relative_path=f"camera/{media_id}.mp4",
        fps_num=fps_num,
        fps_den=fps_den,
        duration_frames=duration_frames,
        width=1920,
        height=1080,
        detector={"name": "test", "params": {}},
        library={"scenedetect": "test", "opencv": "test"},
        shots=selected_shots,
    )


def test_build_edl_converts_50fps_shots_to_contiguous_25fps_timeline() -> None:
    edl = build_edl((_document(),))
    assert len(edl.items) == 2
    first, second = edl.items
    assert (first.src_in_frames, first.src_out_frames) == (0, 40)
    assert (first.rec_in_frames, first.rec_out_frames) == (0, 20)
    assert (second.src_in_frames, second.src_out_frames) == (40, 100)
    assert (second.rec_in_frames, second.rec_out_frames) == (20, 50)
    assert (first.src_fps_num, first.src_fps_den) == (50, 1)
    assert edl.total_frames == 50


def test_build_edl_mixes_source_frame_rates_without_timeline_gaps() -> None:
    first = _document("camera-50", fps_num=50, duration_frames=100)
    second = _document(
        "camera-25",
        fps_num=25,
        duration_frames=100,
        shots=(Shot(id="camera-25-only", media_id="camera-25", start_frame=0, end_frame=100),),
    )
    edl = build_edl((first, second))
    assert [(item.rec_in_frames, item.rec_out_frames) for item in edl.items] == [
        (0, 20),
        (20, 50),
        (50, 150),
    ]


def test_ntsc_30000_1001_conversion_uses_exact_fraction() -> None:
    document = _document(
        "ntsc",
        fps_num=30000,
        fps_den=1001,
        duration_frames=1001,
        shots=(Shot(id="ntsc-shot", media_id="ntsc", start_frame=0, end_frame=1001),),
    )
    edl = build_edl((document,))
    assert edl.items[0].record_duration_frames == 835


def test_half_frame_tie_rounds_up_and_minimum_is_one() -> None:
    document = _document(
        "short",
        fps_num=50,
        duration_frames=1,
        shots=(Shot(id="one-frame", media_id="short", start_frame=0, end_frame=1),),
    )
    edl = build_edl((document,))
    assert edl.items[0].record_duration_frames == 1


def test_custom_sequence_rate_is_supported() -> None:
    document = _document(
        "source",
        fps_num=50,
        duration_frames=100,
        shots=(Shot(id="whole", media_id="source", start_frame=0, end_frame=100),),
    )
    edl = build_edl((document,), sequence=EDLSchema(sequence_fps_num=30))
    assert edl.items[0].record_duration_frames == 60


def test_selection_filters_shots_and_preserves_document_order() -> None:
    document = _document()
    edl = build_edl((document,), selected_shot_ids=("media-a-shot-2",))
    assert len(edl.items) == 1
    assert edl.items[0].src_in_frames == 40
    assert (edl.items[0].rec_in_frames, edl.items[0].rec_out_frames) == (0, 30)


def test_unknown_selected_shot_is_rejected() -> None:
    with pytest.raises(MediaError, match="Unknown selected shot IDs"):
        build_edl((_document(),), selected_shot_ids=("missing-shot",))


def test_duplicate_selected_shot_id_is_rejected() -> None:
    with pytest.raises(MediaError, match="must not contain duplicates"):
        build_edl((_document(),), selected_shot_ids=("media-a-shot-1", "media-a-shot-1"))


def test_empty_selection_is_rejected() -> None:
    with pytest.raises(MediaError, match="At least one shot"):
        build_edl((_document(),), selected_shot_ids=())


def test_duplicate_media_document_is_rejected() -> None:
    document = _document()
    with pytest.raises(MediaError, match="Duplicate media document"):
        build_edl((document, document))


def test_non_contiguous_shots_document_is_rejected() -> None:
    document = _document()
    invalid = document.model_copy(
        update={
            "shots": (
                Shot(id="gap-1", media_id="media-a", start_frame=0, end_frame=39),
                Shot(id="gap-2", media_id="media-a", start_frame=40, end_frame=100),
            )
        }
    )
    with pytest.raises(MediaError, match="contiguous"):
        build_edl((invalid,))


def test_empty_documents_are_rejected() -> None:
    with pytest.raises(MediaError, match="At least one"):
        build_edl(())



def test_build_edl_orders_multicam_shots_by_sync_offsets() -> None:
    from wedding_editor.analysis.edl_builder import extract_media_sync_offsets

    cam_a = _document(
        "cam-a",
        fps_num=25,
        duration_frames=100,
        shots=(
            Shot(id="a-1", media_id="cam-a", start_frame=0, end_frame=40),
            Shot(id="a-2", media_id="cam-a", start_frame=40, end_frame=100),
        ),
    )
    cam_b = _document(
        "cam-b",
        fps_num=25,
        duration_frames=100,
        shots=(
            Shot(id="b-1", media_id="cam-b", start_frame=0, end_frame=40),
            Shot(id="b-2", media_id="cam-b", start_frame=40, end_frame=100),
        ),
    )
    sync_report = {
        "status": "synchronized",
        "reference_camera": "camA",
        "pairs": [
            {"camera_a": "camA", "camera_b": "camB", "offset_frames": -15, "status": "ok"}
        ],
    }
    records = [
        {"id": "cam-a", "relative_path": "camA/clip.mp4"},
        {"id": "cam-b", "relative_path": "camB/clip.mp4"},
    ]
    offsets = extract_media_sync_offsets(sync_report, records)
    assert offsets == {"cam-a": 0, "cam-b": -15}
    edl = build_edl((cam_a, cam_b), sync_offsets=offsets)
    assert [item.media_id for item in edl.items] == ["cam-a", "cam-b", "cam-a", "cam-b"]
    assert edl.items[0].rec_in_frames == 0
    assert edl.total_frames == 200
