"""``models`` uchun unit testlar — kadr (frame) arifmetikasi va validatsiya."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from wedding_editor.core.models import (
    EDL,
    EDLSchema,
    MediaFile,
    Shot,
    TimelineItem,
    Transition,
)


def _media(**overrides: object) -> MediaFile:
    data: dict[str, object] = {
        "id": "camA_001",
        "path": "D:/wedding/CAM_A/0001.MTS",
        "camera": "A",
        "fps_num": 25,
        "fps_den": 1,
        "width": 1920,
        "height": 1080,
        "duration_frames": 250,
    }
    data.update(overrides)
    return MediaFile.model_validate(data)


def _item(**overrides: object) -> TimelineItem:
    data: dict[str, object] = {
        "media_id": "camA_001",
        "src_in_frames": 0,
        "src_out_frames": 50,
        "rec_in_frames": 0,
        "rec_out_frames": 50,
    }
    data.update(overrides)
    return TimelineItem.model_validate(data)


class TestMediaFile:
    def test_fps_property(self) -> None:
        assert _media().fps == 25.0

    def test_ntsc_detection(self) -> None:
        assert _media(fps_num=30000, fps_den=1001).is_ntsc is True
        assert _media().is_ntsc is False

    def test_rotation_must_be_multiple_of_90(self) -> None:
        with pytest.raises(ValidationError):
            _media(rotation=45)


class TestShot:
    def test_duration_is_derived(self) -> None:
        shot = Shot(id="s1", media_id="m", start_frame=100, end_frame=175)
        assert shot.duration_frames == 75

    def test_end_must_follow_start(self) -> None:
        with pytest.raises(ValidationError):
            Shot(id="s1", media_id="m", start_frame=100, end_frame=100)


class TestTransition:
    def test_cut_has_zero_duration(self) -> None:
        assert Transition(kind="cut").duration_frames == 0

    def test_cut_with_duration_is_invalid(self) -> None:
        with pytest.raises(ValidationError):
            Transition(kind="cut", duration_frames=12)

    def test_effect_requires_duration(self) -> None:
        with pytest.raises(ValidationError):
            Transition(kind="dissolve", duration_frames=0)

    def test_valid_dissolve(self) -> None:
        assert Transition(kind="dissolve", duration_frames=24).duration_frames == 24


class TestTimelineItem:
    def test_valid_item(self) -> None:
        item = _item()
        assert item.record_duration_frames == 50

    def test_source_fps_defaults_to_25(self) -> None:
        item = _item()
        assert item.src_fps_num == 25
        assert item.src_fps_den == 1

    def test_source_fps_must_be_positive(self) -> None:
        with pytest.raises(ValidationError):
            _item(src_fps_num=0)

    def test_speed_change_allows_different_lengths(self) -> None:
        item = _item(src_out_frames=100, speed=0.5)
        assert item.record_duration_frames == 50

    def test_reversed_range_is_rejected(self) -> None:
        with pytest.raises(ValidationError):
            _item(src_in_frames=50, src_out_frames=10)

    def test_reversed_record_range_is_rejected(self) -> None:
        """``rec_out > rec_in`` — fps tekshiruvidan qat'i nazar geometriya qoidasi."""
        with pytest.raises(ValidationError):
            _item(rec_in_frames=50, rec_out_frames=10)


class TestEDL:
    @pytest.mark.parametrize(
        ("source_fps_num", "source_fps_den", "source_length", "record_length", "valid"),
        [
            (50, 1, 100, 50, True),
            (50, 1, 101, 50, True),
            (50, 1, 100, 100, False),
            (25, 1, 100, 99, False),
            (30000, 1001, 1001, 835, True),
            (50, 1, 1, 1, True),
        ],
    )
    def test_fps_conformance(
        self,
        source_fps_num: int,
        source_fps_den: int,
        source_length: int,
        record_length: int,
        valid: bool,
    ) -> None:
        item = _item(
            src_out_frames=source_length,
            rec_out_frames=record_length,
            src_fps_num=source_fps_num,
            src_fps_den=source_fps_den,
        )
        if valid:
            EDL(sequence=EDLSchema(), items=(item,))
        else:
            with pytest.raises(ValidationError, match="EDL conformance"):
                EDL(sequence=EDLSchema(), items=(item,))

    def test_non_unit_speed_skips_fps_conformance(self) -> None:
        item = _item(src_out_frames=100, rec_out_frames=50, speed=2.0, src_fps_num=50)
        EDL(sequence=EDLSchema(), items=(item,))

    def test_schema_version_is_two(self) -> None:
        assert EDLSchema().schema_version == 2
        with pytest.raises(ValidationError):
            EDLSchema(schema_version=1)

    def test_contiguous_timeline_is_valid(self) -> None:
        edl = EDL(
            sequence=EDLSchema(),
            items=(
                _item(rec_in_frames=0, rec_out_frames=50),
                _item(rec_in_frames=50, rec_out_frames=100),
            ),
        )
        assert edl.total_frames == 100
        assert edl.duration_seconds == pytest.approx(4.0)

    def test_gap_is_rejected(self) -> None:
        with pytest.raises(ValidationError):
            EDL(
                sequence=EDLSchema(),
                items=(
                    _item(rec_in_frames=0, rec_out_frames=50),
                    _item(rec_in_frames=75, rec_out_frames=100),
                ),
            )

    def test_must_start_at_frame_zero(self) -> None:
        with pytest.raises(ValidationError):
            EDL(sequence=EDLSchema(), items=(_item(rec_in_frames=25, rec_out_frames=75),))

    def test_empty_edl_is_zero_length(self) -> None:
        edl = EDL(sequence=EDLSchema(), items=())
        assert edl.total_frames == 0
        assert edl.duration_seconds == 0.0

    def test_video_track_absent_skips_continuity(self) -> None:
        """Faqat titr bo'lsa (1-trek yo'q) kontiguallik tekshiruvi o'tkazib yuboriladi."""
        edl = EDL(
            sequence=EDLSchema(),
            items=(_item(kind="TITLE", track=2, rec_in_frames=90, rec_out_frames=140),),
        )
        assert edl.total_frames == 140
