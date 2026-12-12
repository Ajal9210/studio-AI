"""Ma'lumot modellari (JSON kontraktlar).

**Qat'iy qoida:** vaqt faqat **butun kadr (integer frame)** da saqlanadi.
Float sekund ishlatilmaydi — bu XML drift va round-off xatolarining asosiy sababi.

Bu modellar pipeline bosqichlari orasidagi yagona kontrakt hisoblanadi:
har bir bosqich diskdagi JSON faylni shu modelga validatsiya qilib o'qiydi.
"""

from __future__ import annotations

from fractions import Fraction
from itertools import pairwise
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

__all__ = [
    "EDL",
    "EDLSchema",
    "MediaFile",
    "Shot",
    "ShotScore",
    "SyncResult",
    "TimelineItem",
    "Transition",
    "TransitionKind",
]

NonNegativeFrame = Annotated[int, Field(ge=0)]
PositiveFrame = Annotated[int, Field(gt=0)]
TransitionKind = Literal[
    "cut",
    "dissolve",
    "whip_pan",
    "zoom_blur",
    "glitch",
    "film_burn",
    "fade_from_black",
    "fade_to_black",
]
TimelineKind = Literal["VIDEO", "TITLE", "INTRO", "OUTRO"]


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class MediaFile(_Frozen):
    """Bitta xom media fayl (ffprobe natijasidan normallashtirilgan)."""

    id: str
    path: str
    camera: str
    fps_num: int = Field(gt=0)
    fps_den: int = Field(gt=0)
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    duration_frames: NonNegativeFrame
    rotation: int = 0
    audio_rate: int = 48000
    audio_channels: int = Field(default=2, ge=0)
    sha256: str | None = None

    @property
    def fps(self) -> float:
        return self.fps_num / self.fps_den

    @property
    def is_ntsc(self) -> bool:
        return self.fps_den == 1001

    @model_validator(mode="after")
    def _check_rotation(self) -> MediaFile:
        if self.rotation % 90 != 0:
            raise ValueError(f"rotation 90 ga karrali bo'lishi kerak, berilgan: {self.rotation}")
        return self


class Shot(_Frozen):
    """Sahna detektori ajratgan bitta uzluksiz kadr."""

    id: str
    media_id: str
    start_frame: NonNegativeFrame
    end_frame: NonNegativeFrame
    scene_score: float = 0.0

    @model_validator(mode="after")
    def _check_order(self) -> Shot:
        if self.end_frame <= self.start_frame:
            raise ValueError(
                f"Shot {self.id}: end_frame ({self.end_frame}) > start_frame "
                f"({self.start_frame}) bo'lishi shart"
            )
        return self

    @property
    def duration_frames(self) -> int:
        return self.end_frame - self.start_frame


class SyncResult(_Frozen):
    """Ikki kamera orasidagi sinxron natijasi."""

    camera_a: str
    camera_b: str
    offset_frames: int
    offset_seconds: float
    confidence_db: float
    method: Literal["fft_envelope", "gcc_phat", "manual"] = "fft_envelope"
    status: Literal["ok", "low_confidence", "failed"] = "ok"

    @property
    def needs_manual_review(self) -> bool:
        return self.status != "ok"


class ShotScore(_Frozen):
    """Kadr sifatining bahosi (0..1 oralig'ida normalangan)."""

    shot_id: str
    sharpness: float = Field(ge=0.0, le=1.0)
    exposure: float = Field(ge=0.0, le=1.0)
    stability: float = Field(ge=0.0, le=1.0)
    face_ratio: float = Field(ge=0.0, le=1.0)
    audio_db: float = 0.0
    duplicate_group: str | None = None
    total: float = Field(ge=0.0, le=1.0)


class Transition(_Frozen):
    kind: TransitionKind = "cut"
    duration_frames: NonNegativeFrame = 0

    @model_validator(mode="after")
    def _check_duration(self) -> Transition:
        if self.kind == "cut" and self.duration_frames != 0:
            raise ValueError("'cut' transition davomiyligi 0 bo'lishi kerak")
        if self.kind != "cut" and self.duration_frames == 0:
            raise ValueError(f"'{self.kind}' transition davomiyligi 0 dan katta bo'lishi kerak")
        return self


class TimelineItem(_Frozen):
    """Timeline'dagi bitta element (klip, titr, intro yoki outro)."""

    kind: TimelineKind = "VIDEO"
    media_id: str
    src_in_frames: NonNegativeFrame
    src_out_frames: NonNegativeFrame
    rec_in_frames: NonNegativeFrame
    rec_out_frames: NonNegativeFrame
    track: int = Field(default=1, ge=1)
    speed: float = Field(default=1.0, gt=0.0)
    src_fps_num: PositiveFrame = 25
    src_fps_den: PositiveFrame = 1
    beat_index: int | None = None
    transition_in: Transition = Field(default_factory=Transition)
    transition_out: Transition = Field(default_factory=Transition)

    @model_validator(mode="after")
    def _check_geometry(self) -> TimelineItem:
        if self.src_out_frames <= self.src_in_frames:
            raise ValueError(
                f"src_out ({self.src_out_frames}) src_in dan "
                f"({self.src_in_frames}) katta bo'lishi shart"
            )
        if self.rec_out_frames <= self.rec_in_frames:
            raise ValueError(
                f"rec_out ({self.rec_out_frames}) rec_in dan "
                f"({self.rec_in_frames}) katta bo'lishi shart"
            )
        return self

    @property
    def record_duration_frames(self) -> int:
        return self.rec_out_frames - self.rec_in_frames


class EDLSchema(_Frozen):
    """Timeline'ning texnik parametrlari."""

    schema_version: Literal[2] = 2
    sequence_fps_num: PositiveFrame = 25
    sequence_fps_den: PositiveFrame = 1
    width: PositiveFrame = 1920
    height: PositiveFrame = 1080
    audio_rate: PositiveFrame = 48000

    @property
    def fps(self) -> float:
        return self.sequence_fps_num / self.sequence_fps_den


class EDL(_Frozen):
    """★ KANONIK KONTRAKT — montaj rejasi.

    Barcha keyingi bosqichlar (XML eksport, hisobot) faqat shu modeldan foydalanadi.
    """

    sequence: EDLSchema
    items: tuple[TimelineItem, ...]
    music_id: str | None = None

    @model_validator(mode="after")
    def _check_continuity(self) -> EDL:
        """Video treklar ketma-ket (bo'shliqsiz) bo'lishi shart."""
        if not self.items:
            return self
        video = sorted(
            (item for item in self.items if item.track == 1),
            key=lambda item: item.rec_in_frames,
        )
        if not video:
            return self
        if video[0].rec_in_frames != 0:
            raise ValueError("Birinchi element 0-kadrdan boshlanishi shart")
        for prev, curr in pairwise(video):
            if curr.rec_in_frames != prev.rec_out_frames:
                raise ValueError(
                    f"Timeline'da uzilish: {prev.rec_out_frames}-kadr tugadi, "
                    f"{curr.rec_in_frames}-kadr boshlandi"
                )
        return self

    @model_validator(mode="after")
    def _check_conformance(self) -> EDL:
        """speed=1 kliplar manba va sequence FPS nisbatiga mos bo'lishi shart."""
        sequence_fps = Fraction(
            self.sequence.sequence_fps_num,
            self.sequence.sequence_fps_den,
        )
        for item in self.items:
            if item.speed != 1.0:
                continue
            source_fps = Fraction(item.src_fps_num, item.src_fps_den)
            source_length = item.src_out_frames - item.src_in_frames
            expected_record_length = Fraction(source_length) * sequence_fps / source_fps
            actual_record_length = item.rec_out_frames - item.rec_in_frames
            difference = abs(Fraction(actual_record_length) - expected_record_length)
            if difference >= 1:
                raise ValueError(
                    f"EDL conformance: media_id={item.media_id}, "
                    f"src={item.src_fps_num}/{item.src_fps_den} fps, "
                    f"sequence={self.sequence.sequence_fps_num}/"
                    f"{self.sequence.sequence_fps_den} fps, "
                    f"expected rec length={expected_record_length}, "
                    f"actual={actual_record_length}; farq 1 kadrdan kichik bo'lishi kerak"
                )
        return self

    @property
    def total_frames(self) -> int:
        if not self.items:
            return 0
        return max(item.rec_out_frames for item in self.items)

    @property
    def duration_seconds(self) -> float:
        return self.total_frames / self.sequence.fps
