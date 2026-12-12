"""Safe FCP7 XML serialization for restoring a saved Premiere snapshot as a NEW sequence."""
from __future__ import annotations

import math
import uuid
from fractions import Fraction
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from wedding_editor.premiere_qc import PremiereQcError, validate_read_only_snapshot


class PremiereRestoreError(ValueError):
    """A saved Premiere snapshot cannot safely become an importable sequence."""


RESTORE_LIMITATIONS = (
    "Effects, transitions, keyframes, and nested sequence metadata are not captured.",
    "Original source frame rates and audio channel mappings are not captured.",
    "Speed-changed clips are rejected when source and timeline durations differ.",
)


def _frame(seconds: Any, fps: Fraction, *, label: str) -> int:
    try:
        value = Fraction(str(seconds))
    except (ValueError, TypeError, ZeroDivisionError) as exc:
        raise PremiereRestoreError(f"Invalid {label} time.") from exc
    if value < 0:
        raise PremiereRestoreError(f"Negative {label} time is not supported.")
    frames = value * fps
    return (2 * frames.numerator + frames.denominator) // (2 * frames.denominator)


def _rate(node: ET.Element, fps: Fraction) -> None:
    ET.SubElement(node, "rate")
    rate = node.find("rate")
    assert rate is not None
    ET.SubElement(rate, "timebase").text = str(round(float(fps)))
    ET.SubElement(rate, "ntsc").text = "TRUE" if fps.denominator != 1 else "FALSE"


def build_restore_xml(snapshot: Any, *, sequence_name: str | None = None) -> str:
    """Build a new FCP7 sequence from a validated read-only snapshot.

    The source sequence is never edited. Clips with missing/offline paths or
    unsupported fractional timing are rejected instead of guessed.
    """
    try:
        data = validate_read_only_snapshot(snapshot)
    except PremiereQcError as exc:
        raise PremiereRestoreError("Saved Premiere snapshot failed validation.") from exc

    sequence = data["sequence"]
    raw_fps = sequence.get("fps_estimate")
    if isinstance(raw_fps, bool) or not isinstance(raw_fps, (int, float)) or not math.isfinite(raw_fps) or raw_fps <= 0:
        raise PremiereRestoreError("Saved sequence has no reliable frame rate.")
    fps = Fraction(str(raw_fps)).limit_denominator(1001)
    if fps <= 0:
        raise PremiereRestoreError("Saved sequence frame rate is invalid.")
    width = int(sequence.get("frame_width") or 0)
    height = int(sequence.get("frame_height") or 0)
    if not 1 <= width <= 16384 or not 1 <= height <= 16384:
        raise PremiereRestoreError("Saved sequence dimensions are missing or invalid.")

    name = (sequence_name or f"{str(sequence.get('name') or 'Premiere Sequence')[:180]} - Restored").strip()
    if not name:
        raise PremiereRestoreError("Restore sequence name cannot be empty.")

    root = ET.Element("xmeml", {"version": "5"})
    seq = ET.SubElement(
        root, "sequence", {"id": f"studio-ai-restored-sequence-{uuid.uuid4().hex}"}
    )
    ET.SubElement(seq, "name").text = name
    duration_node = ET.SubElement(seq, "duration")
    _rate(seq, fps)
    timecode = ET.SubElement(seq, "timecode")
    _rate(timecode, fps)
    ET.SubElement(timecode, "string").text = "00:00:00:00"
    ET.SubElement(timecode, "frame").text = "0"
    ET.SubElement(timecode, "displayformat").text = "NDF"
    media = ET.SubElement(seq, "media")
    video = ET.SubElement(media, "video")
    fmt = ET.SubElement(video, "format")
    sample = ET.SubElement(fmt, "samplecharacteristics")
    ET.SubElement(sample, "width").text = str(width)
    ET.SubElement(sample, "height").text = str(height)
    _rate(sample, fps)

    file_ids: dict[str, str] = {}
    sequence_end = 0

    def append_tracks(parent: ET.Element, track_key: str, media_type: str) -> None:
        nonlocal sequence_end
        for track_index, track_data in enumerate(data[track_key]):
            track = ET.SubElement(parent, "track")
            for clip_index, clip in enumerate(track_data["clips"]):
                raw_path = clip.get("media_path")
                if not isinstance(raw_path, str) or not raw_path.strip():
                    raise PremiereRestoreError("Saved clip has no local media path.")
                path = Path(raw_path)
                if not path.is_absolute() or path.is_symlink():
                    raise PremiereRestoreError("Saved clip media path is not an absolute regular path.")
                try:
                    path = path.resolve(strict=True)
                except OSError as exc:
                    raise PremiereRestoreError(f"Saved media is offline: {raw_path}") from exc
                if not path.is_file():
                    raise PremiereRestoreError(f"Saved media is not a regular file: {raw_path}")

                start = _frame(clip.get("start_seconds"), fps, label="timeline start")
                end = _frame(clip.get("end_seconds"), fps, label="timeline end")
                source_in = _frame(clip.get("in_seconds"), fps, label="source in")
                source_out = _frame(clip.get("out_seconds"), fps, label="source out")
                if end <= start or source_out <= source_in:
                    raise PremiereRestoreError("Saved clip has zero or negative duration.")
                duration = end - start
                if duration != source_out - source_in:
                    raise PremiereRestoreError(
                        "Clip source and timeline durations differ; speed changes or mixed source timing cannot be restored safely."
                    )
                sequence_end = max(sequence_end, end)
                key = str(path).casefold()
                file_id = file_ids.setdefault(key, f"studio-ai-file-{len(file_ids) + 1}")

                clipitem = ET.SubElement(track, "clipitem", {"id": f"{media_type}-{track_index + 1}-{clip_index + 1}"})
                ET.SubElement(clipitem, "name").text = str(clip.get("name") or path.name)
                ET.SubElement(clipitem, "duration").text = str(duration)
                _rate(clipitem, fps)
                ET.SubElement(clipitem, "start").text = str(start)
                ET.SubElement(clipitem, "end").text = str(end)
                ET.SubElement(clipitem, "in").text = str(source_in)
                ET.SubElement(clipitem, "out").text = str(source_out)
                ET.SubElement(clipitem, "enabled").text = "TRUE"
                if media_type == "audio":
                    source_track = ET.SubElement(clipitem, "sourcetrack")
                    ET.SubElement(source_track, "mediatype").text = "audio"
                    ET.SubElement(source_track, "trackindex").text = "1"
                file_node = ET.SubElement(clipitem, "file", {"id": file_id})
                ET.SubElement(file_node, "name").text = path.name
                ET.SubElement(file_node, "pathurl").text = path.as_uri()
                ET.SubElement(file_node, "duration").text = str(source_out)
                _rate(file_node, fps)
                ET.SubElement(clipitem, "logginginfo")
                ET.SubElement(clipitem, "labels")
            ET.SubElement(track, "enabled").text = "TRUE"
            ET.SubElement(track, "locked").text = "FALSE"

    append_tracks(video, "video_tracks", "video")
    audio_tracks = data["audio_tracks"]
    if audio_tracks:
        audio = ET.SubElement(media, "audio")
        ET.SubElement(audio, "numOutputChannels").text = "2"
        audio_fmt = ET.SubElement(audio, "format")
        sample = ET.SubElement(audio_fmt, "samplecharacteristics")
        ET.SubElement(sample, "depth").text = "16"
        ET.SubElement(sample, "samplerate").text = "48000"
        append_tracks(audio, "audio_tracks", "audio")

    if sequence_end <= 0:
        raise PremiereRestoreError("Saved sequence has no clips to restore.")
    duration_node.text = str(sequence_end)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True).decode("utf-8")
