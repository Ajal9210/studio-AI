"""Independent, read-only structural checks for Premiere-compatible FCP7 XML.

This validator never opens media paths referenced by XML and never modifies input.
Usage: python validate_fcp7_xml.py path/to/export.xml
"""
from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from pathlib import Path


def _integer(node: ET.Element, tag: str, context: str) -> int:
    raw = node.findtext(tag)
    try:
        return int(raw) if raw is not None else -1
    except ValueError as exc:
        raise ValueError(f"{context}: {tag} must be an integer") from exc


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

    video = sequence.find("./media/video")
    if video is None:
        raise ValueError("Missing sequence video section")
    tracks = video.findall("track")
    if len(tracks) < 2:
        raise ValueError("Multicam hand-off requires at least two video tracks")

    file_paths: dict[str, str] = {}
    clip_ids: set[str] = set()
    clip_count = 0
    for track_index, track in enumerate(tracks, start=1):
        for clip in track.findall("clipitem"):
            clip_count += 1
            clip_id = clip.get("id")
            if not clip_id or clip_id in clip_ids:
                raise ValueError("Clipitem IDs must be present and unique")
            clip_ids.add(clip_id)
            start = _integer(clip, "start", clip_id)
            end = _integer(clip, "end", clip_id)
            source_in = _integer(clip, "in", clip_id)
            source_out = _integer(clip, "out", clip_id)
            if start < 0 or end <= start or end > sequence_duration:
                raise ValueError(f"{clip_id}: invalid record range")
            if source_in < 0 or source_out <= source_in:
                raise ValueError(f"{clip_id}: invalid source range")
            file_node = clip.find("file")
            if file_node is None:
                raise ValueError(f"{clip_id}: missing media file reference")
            file_id = file_node.get("id")
            path_url = file_node.findtext("pathurl")
            if not file_id or not path_url or not path_url.startswith("file://"):
                raise ValueError(f"{clip_id}: missing absolute file URI")
            previous = file_paths.get(file_id)
            if previous is not None and previous != path_url:
                raise ValueError(f"{file_id}: conflicting file URI references")
            file_paths[file_id] = path_url

    if clip_count < len(tracks):
        raise ValueError("Every multicam track must contain at least one clip")
    return {
        "video_tracks": len(tracks),
        "video_clipitems": clip_count,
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
