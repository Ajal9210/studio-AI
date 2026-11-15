"""Independent, read-only structural checks for Premiere-compatible FCP7 XML."""
from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import unquote, urlsplit


def _integer(node: ET.Element, tag: str, context: str) -> int:
    raw = node.findtext(tag)
    try:
        return int(raw) if raw is not None else -1
    except ValueError as exc:
        raise ValueError(f"{context}: {tag} must be an integer") from exc


def _validate_file_ref(clip: ET.Element, clip_id: str, file_paths: dict[str, str],
                       uri_ids: dict[str, str]) -> None:
    file_node = clip.find("file")
    if file_node is None:
        raise ValueError(f"{clip_id}: missing media file reference")
    file_id = file_node.get("id")
    raw_uri = file_node.findtext("pathurl")
    if not file_id or not raw_uri:
        raise ValueError(f"{clip_id}: missing file ID or URI")
    parsed = urlsplit(raw_uri)
    decoded_path = unquote(parsed.path)
    if parsed.scheme != "file" or parsed.netloc not in ("", "localhost") or not decoded_path:
        raise ValueError(f"{clip_id}: expected an absolute local file URI")
    # file:///C:/... is the canonical Windows form; /... is the POSIX form.
    if not (decoded_path.startswith("/") or (len(decoded_path) >= 3 and decoded_path[1:3] in (":/", ":\\"))):
        raise ValueError(f"{clip_id}: file URI path is not absolute")
    previous = file_paths.get(file_id)
    if previous is not None and previous != raw_uri:
        raise ValueError(f"{file_id}: conflicting file URI references")
    previous_id = uri_ids.get(raw_uri)
    if previous_id is not None and previous_id != file_id:
        raise ValueError(f"{raw_uri}: duplicate media URI has conflicting file IDs")
    file_paths[file_id] = raw_uri
    uri_ids[raw_uri] = file_id


def _validate_track_clips(tracks: list[ET.Element], sequence_duration: int,
                          kind: str, file_paths: dict[str, str],
                          uri_ids: dict[str, str], clip_ids: set[str]) -> int:
    count = 0
    for track_index, track in enumerate(tracks, start=1):
        clips = track.findall("clipitem")
        if not clips:
            raise ValueError(f"Every {kind} track must contain at least one clip")
        for clip in clips:
            count += 1
            clip_id = clip.get("id")
            if not clip_id or clip_id in clip_ids:
                raise ValueError("Clipitem IDs must be present and globally unique")
            clip_ids.add(clip_id)
            start = _integer(clip, "start", clip_id)
            end = _integer(clip, "end", clip_id)
            source_in = _integer(clip, "in", clip_id)
            source_out = _integer(clip, "out", clip_id)
            if start < 0 or end <= start or end > sequence_duration:
                raise ValueError(f"{clip_id}: invalid record range")
            if source_in < 0 or source_out <= source_in:
                raise ValueError(f"{clip_id}: invalid source range")
            if end - start != source_out - source_in:
                raise ValueError(f"{clip_id}: record and source durations differ")
            _validate_file_ref(clip, clip_id, file_paths, uri_ids)
    return count


def validate(path: Path) -> dict[str, int]:
    if not path.is_file():
        raise ValueError(f"XML file does not exist: {path}")
    root = ET.parse(path).getroot()
    if root.tag != "xmeml" or root.get("version") != "5":
        raise ValueError("Expected an XMEML version 5 document")
    sequence = root.find("sequence")
    if sequence is None:
        raise ValueError("Missing sequence")
    sequence_duration = _integer(sequence, "duration", "sequence")
    if sequence_duration <= 0:
        raise ValueError("Sequence duration must be positive")
    rate = sequence.find("rate")
    if rate is None or _integer(rate, "timebase", "sequence rate") <= 0:
        raise ValueError("Sequence timebase is missing or invalid")
    if rate.findtext("ntsc") not in ("TRUE", "FALSE"):
        raise ValueError("Sequence NTSC flag is missing or invalid")

    video = sequence.find("./media/video")
    if video is None:
        raise ValueError("Missing sequence video section")
    video_tracks = video.findall("track")
    if len(video_tracks) < 2:
        raise ValueError("Multicam hand-off requires at least two video tracks")

    file_paths: dict[str, str] = {}
    uri_ids: dict[str, str] = {}
    clip_ids: set[str] = set()
    video_count = _validate_track_clips(video_tracks, sequence_duration, "video",
                                        file_paths, uri_ids, clip_ids)
    audio = sequence.find("./media/audio")
    audio_tracks = audio.findall("track") if audio is not None else []
    audio_count = _validate_track_clips(audio_tracks, sequence_duration, "audio",
                                        file_paths, uri_ids, clip_ids) if audio_tracks else 0
    return {
        "video_tracks": len(video_tracks),
        "audio_tracks": len(audio_tracks),
        "video_clipitems": video_count,
        "audio_clipitems": audio_count,
        "unique_media_files": len(file_paths),
        "sequence_duration_frames": sequence_duration,
    }


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: python validate_fcp7_xml.py path/to/export.xml", file=sys.stderr)
        return 2
    try:
        summary = validate(Path(sys.argv[1]))
    except (OSError, ET.ParseError, ValueError) as exc:
        print(f"FCP7 XML validation: FAIL: {exc}", file=sys.stderr)
        return 1
    print("FCP7 XML structure: PASS")
    for key, value in summary.items():
        print(f"{key}: {value}")
    print("No referenced source media was opened.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
