"""Deterministic, read-only comparison of a Premiere snapshot with handoff FCP7 XML."""
from __future__ import annotations

import math
import re
from datetime import UTC, datetime
from pathlib import PureWindowsPath
from typing import Any
from urllib.parse import unquote, urlparse
from xml.etree import ElementTree as ET

QC_SCHEMA = "studio-ai-premiere-post-import-qc/1"
CHECK_IDS = (
    "sequence_fps", "video_track_count", "audio_track_count", "clip_count",
    "media_identity", "clip_durations", "clip_offsets",
)


def _int_text(node: ET.Element | None, path: str) -> int | None:
    raw = node.findtext(path) if node is not None else None
    try:
        return int(raw) if raw is not None else None
    except (TypeError, ValueError):
        return None


def _xml_fps(sequence: ET.Element) -> float | None:
    rate = sequence.find("rate")
    timebase = _int_text(rate, "timebase")
    ntsc = rate.findtext("ntsc") if rate is not None else None
    if timebase is None or timebase <= 0 or ntsc not in {"TRUE", "FALSE"}:
        return None
    return timebase * (1000.0 / 1001.0) if ntsc == "TRUE" else float(timebase)


def _normal_path(value: Any, *, is_uri: bool = False) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    raw = value.strip()
    if is_uri:
        parsed = urlparse(raw)
        if parsed.scheme.casefold() != "file":
            return None
        raw = unquote(parsed.path)
        if parsed.netloc:
            raw = "//" + parsed.netloc + raw
        if re.match(r"^/[A-Za-z]:/", raw):
            raw = raw[1:]
    raw = raw.replace("/", "\\")
    # Premiere and XML may differ only by Windows path casing.
    return str(PureWindowsPath(raw)).casefold()


def _tracks(sequence: ET.Element, media_type: str) -> list[list[ET.Element]] | None:
    node = sequence.find(f"media/{media_type}")
    if node is None:
        return [] if media_type == "audio" else None
    return [track.findall("clipitem") for track in node.findall("track")]


def _check(
    check_id: str,
    expected: Any,
    actual: Any,
    status: str,
    detail: str = "",
) -> dict[str, Any]:
    item = {"check_id": check_id, "status": status, "expected": expected, "actual": actual}
    if detail:
        item["detail"] = detail
    return item


def compare_snapshot_to_handoff_xml(
    *, xml_text: str, snapshot: dict[str, Any], command_id: str,
    receipt_id: str, xml_sha256: str, checked_at: str | None = None,
) -> dict[str, Any]:
    """Compare structure and timing only; never opens media or mutates Premiere."""
    try:
        root = ET.fromstring(xml_text)
        sequence = root.find("sequence") if root.tag == "xmeml" else None
    except ET.ParseError as exc:
        raise ValueError("Handoff XML is not valid XML.") from exc
    if sequence is None:
        raise ValueError("Handoff XML has no FCP7 sequence.")
    if snapshot.get("schema") != "studio-ai-premiere-sequence-snapshot/1":
        raise ValueError("Unsupported sequence snapshot schema.")

    expected_fps = _xml_fps(sequence)
    seq_info = snapshot.get("sequence") if isinstance(snapshot.get("sequence"), dict) else {}
    actual_fps = seq_info.get("fps_estimate")
    if (
        expected_fps is None
        or not isinstance(actual_fps, (int, float))
        or isinstance(actual_fps, bool)
        or not math.isfinite(actual_fps)
    ):
        fps_check = _check(
            "sequence_fps",
            expected_fps,
            actual_fps,
            "warn",
            "FPS ma'lumoti yetarli emas.",
        )
    else:
        fps_check = _check("sequence_fps", expected_fps, actual_fps,
                           "pass" if abs(expected_fps - actual_fps) <= 0.002 else "fail")

    expected_tracks = {kind: _tracks(sequence, kind) for kind in ("video", "audio")}
    actual_tracks = {
        "video": (
            snapshot.get("video_tracks")
            if isinstance(snapshot.get("video_tracks"), list)
            else None
        ),
        "audio": (
            snapshot.get("audio_tracks")
            if isinstance(snapshot.get("audio_tracks"), list)
            else None
        ),
    }
    checks = [fps_check]
    for kind, check_id in (("video", "video_track_count"), ("audio", "audio_track_count")):
        exp, act = expected_tracks[kind], actual_tracks[kind]
        if exp is None or act is None:
            checks.append(
                _check(
                    check_id,
                    len(exp) if exp is not None else None,
                    len(act) if act is not None else None,
                    "warn",
                    "Track ma'lumoti yetishmaydi.",
                )
            )
        else:
            checks.append(
                _check(
                    check_id,
                    len(exp),
                    len(act),
                    "pass" if len(exp) == len(act) else "fail",
                )
            )

    if any(expected_tracks[k] is None or actual_tracks[k] is None for k in ("video", "audio")):
        checks.extend([
            _check("clip_count", None, None, "warn", "Clip ro'yxatlari mavjud emas."),
            _check(
                "media_identity",
                None,
                None,
                "warn",
                "Media identifikatsiyasini tekshirib bo'lmadi.",
            ),
            _check("clip_durations", None, None, "warn", "Clip davomiyliklari mavjud emas."),
            _check("clip_offsets", None, None, "warn", "Clip joylashuvlari mavjud emas."),
        ])
    else:
        exp_counts = [
            len(track)
            for kind in ("video", "audio")
            for track in (expected_tracks[kind] or [])
        ]
        act_counts = [
            int(track.get("clip_count", 0))
            for kind in ("video", "audio")
            for track in (actual_tracks[kind] or [])
            if isinstance(track, dict)
        ]
        checks.append(
            _check(
                "clip_count",
                exp_counts,
                act_counts,
                "pass" if exp_counts == act_counts else "fail",
            )
        )

        media_results: list[bool] = []
        duration_results: list[bool] = []
        offset_results: list[bool] = []
        missing = False
        for kind in ("video", "audio"):
            exp_tracks = expected_tracks[kind] or []
            act_tracks = actual_tracks[kind] or []
            if len(exp_tracks) != len(act_tracks):
                missing = True
                continue
            for exp_clips, act_track in zip(exp_tracks, act_tracks, strict=True):
                if not isinstance(act_track, dict) or not isinstance(act_track.get("clips"), list):
                    missing = True
                    continue
                act_clips = act_track["clips"]
                if len(exp_clips) != len(act_clips):
                    missing = True
                    continue
                for exp_clip, act_clip in zip(exp_clips, act_clips, strict=True):
                    start, end = _int_text(exp_clip, "start"), _int_text(exp_clip, "end")
                    source_in, source_out = _int_text(exp_clip, "in"), _int_text(exp_clip, "out")
                    vals = [
                        act_clip.get(key)
                        for key in (
                            "start_seconds",
                            "end_seconds",
                            "in_seconds",
                            "out_seconds",
                        )
                    ]
                    if (
                        expected_fps is None
                        or any(
                            not isinstance(value, (int, float))
                            or isinstance(value, bool)
                            or not math.isfinite(value)
                            for value in vals
                        )
                        or any(
                            value is None
                            for value in (start, end, source_in, source_out)
                        )
                    ):
                        missing = True
                    else:
                        actual_frames = [round(v * expected_fps) for v in vals]
                        offset_results.append(actual_frames[0] == start)
                        duration_results.append(
                            (actual_frames[1] - actual_frames[0]) == (end - start)
                            and (actual_frames[3] - actual_frames[2])
                            == (source_out - source_in)
                        )
                    xml_file = exp_clip.find("file/pathurl")
                    expected_path = _normal_path(
                        xml_file.text if xml_file is not None else None,
                        is_uri=True,
                    )
                    actual_path = _normal_path(act_clip.get("media_path"))
                    if expected_path is None or actual_path is None:
                        missing = True
                    else:
                        media_results.append(expected_path == actual_path)

        def aggregate(check_id: str, results: list[bool], detail: str) -> dict[str, Any]:
            if missing or not results:
                return _check(check_id, "all clips match", "incomplete", "warn", detail)
            return _check(check_id, "all clips match", "match" if all(results) else "mismatch",
                          "pass" if all(results) else "fail")
        checks.extend([
            aggregate(
                "media_identity",
                media_results,
                "Media path aniqlanmadi yoki clip mosligi to'liq emas.",
            ),
            aggregate("clip_durations", duration_results, "Clip vaqt maydonlari to'liq emas."),
            aggregate("clip_offsets", offset_results, "Clip boshlanish vaqti to'liq emas."),
        ])

    statuses = {item["status"] for item in checks}
    status = "fail" if "fail" in statuses else ("review_required" if "warn" in statuses else "pass")
    return {
        "schema": QC_SCHEMA, "command_id": command_id, "receipt_id": receipt_id,
        "handoff_xml_sha256": xml_sha256,
        "checked_at": checked_at or datetime.now(UTC).isoformat(),
        "status": status, "read_only": True, "project_modified": False,
        "source_media_modified": False, "auto_repair": False, "checks": checks,
    }
