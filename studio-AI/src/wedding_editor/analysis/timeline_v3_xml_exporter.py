"""Pure FCP7 XML serializer for validated Timeline V3 contracts.

This module serializes timeline metadata only. It never opens, reads, copies,
or writes source media and does not interact with Premiere Pro.
"""

from __future__ import annotations

from collections.abc import Mapping
from fractions import Fraction
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from wedding_editor.core.errors import MediaError
from wedding_editor.core.timeline_v3 import (
    AudioClip,
    TimelineSequence,
    TimelineTrack,
    TimelineTransition,
    TimelineV3,
    VideoClip,
)


def _rate(parent: ET.Element, numerator: int, denominator: int) -> None:
    if denominator == 1:
        timebase = numerator
        ntsc = "FALSE"
    elif denominator == 1001 and numerator % 1000 == 0:
        timebase = numerator // 1000
        ntsc = "TRUE"
    else:
        raise MediaError(f"FCP7 XML cannot represent frame rate {numerator}/{denominator}.")
    rate = ET.SubElement(parent, "rate")
    ET.SubElement(rate, "timebase").text = str(timebase)
    ET.SubElement(rate, "ntsc").text = ntsc


def _round_fraction_half_up(value: Fraction) -> int:
    if value < 0:
        raise MediaError("A source position cannot be negative.")
    return (2 * value.numerator + value.denominator) // (2 * value.denominator)


def _source_frame_to_sequence_frame(
    source_frame: int,
    *,
    source_fps_num: int,
    source_fps_den: int,
    sequence: TimelineSequence,
) -> int:
    return int(
        Fraction(
            source_frame * sequence.fps_num * source_fps_den,
            source_fps_num * sequence.fps_den,
        )
    )


def _sample_to_sequence_frame(
    sample: int,
    *,
    sample_rate: int,
    sequence: TimelineSequence,
) -> int:
    return int(
        Fraction(
            sample * sequence.fps_num,
            sample_rate * sequence.fps_den,
        )
    )


def _manifest_assets(
    media_manifest: Mapping[str, Any],
) -> dict[str, dict[str, Any]]:
    if media_manifest.get("schema") != "ai-editor-media-manifest/1":
        raise MediaError("Unsupported or missing media manifest schema.")
    raw_assets = media_manifest.get("media")
    if not isinstance(raw_assets, list):
        raise MediaError("Media manifest must contain a media list.")
    assets: dict[str, dict[str, Any]] = {}
    for item in raw_assets:
        if not isinstance(item, dict):
            raise MediaError("Media manifest entries must be objects.")
        media_id = item.get("media_id")
        media_ref = item.get("media_ref")
        media_type = item.get("media_type")
        if not isinstance(media_id, str) or not media_id:
            raise MediaError("Media manifest entry has no media_id.")
        if media_id in assets:
            raise MediaError(f"Duplicate media manifest ID: {media_id}")
        if not isinstance(media_ref, str) or not media_ref:
            raise MediaError(f"Media manifest entry has no relative media_ref: {media_id}")
        relative = Path(media_ref)
        if relative.is_absolute() or relative.drive or ".." in relative.parts:
            raise MediaError(f"Unsafe media manifest path for {media_id}: {media_ref}")
        if media_type not in {"video", "audio"}:
            raise MediaError(f"Unsupported media type for {media_id}: {media_type}")
        assets[media_id] = item
    return assets


def _resolve_media_paths(
    media_ids: set[str],
    media_paths: Mapping[str, str | Path],
) -> dict[str, Path]:
    resolved: dict[str, Path] = {}
    for media_id in sorted(media_ids):
        raw_path = media_paths.get(media_id)
        if raw_path is None:
            raise MediaError(f"Missing absolute source path for media ID: {media_id}")
        path = Path(raw_path)
        if not path.is_absolute():
            raise MediaError(f"Source path must be absolute for media ID: {media_id}")
        resolved[media_id] = path
    return resolved


def _audio_stream(
    asset: Mapping[str, Any],
    stream_id: str,
    media_id: str,
) -> tuple[int, Mapping[str, Any]]:
    streams = asset.get("audio_streams")
    if not isinstance(streams, list):
        raise MediaError(f"Audio stream manifest is missing for media ID: {media_id}")
    for index, stream in enumerate(streams, start=1):
        if not isinstance(stream, dict):
            raise MediaError(f"Invalid audio stream metadata for media ID: {media_id}")
        if stream.get("stream_id") == stream_id:
            sample_rate = stream.get("sample_rate")
            channels = stream.get("channels")
            duration_samples = stream.get("duration_samples")
            if (
                not isinstance(sample_rate, int)
                or isinstance(sample_rate, bool)
                or sample_rate <= 0
                or not isinstance(channels, int)
                or isinstance(channels, bool)
                or channels <= 0
                or not isinstance(duration_samples, int)
                or isinstance(duration_samples, bool)
                or duration_samples <= 0
            ):
                raise MediaError(f"Incomplete audio stream metadata for {media_id}:{stream_id}")
            return index, stream
    raise MediaError(f"Audio stream {stream_id} is missing from media ID: {media_id}")


def _validate_media_for_clips(
    timeline: TimelineV3,
    assets: Mapping[str, dict[str, Any]],
) -> dict[tuple[str, str], tuple[int, Mapping[str, Any]]]:
    used_ids = {clip.media_id for clip in timeline.clips}
    missing = used_ids - set(assets)
    if missing:
        raise MediaError("Media manifest is missing IDs: " + ", ".join(sorted(missing)))
    streams: dict[tuple[str, str], tuple[int, Mapping[str, Any]]] = {}
    for clip in timeline.clips:
        asset = assets[clip.media_id]
        if isinstance(clip, VideoClip):
            if asset["media_type"] != "video":
                raise MediaError(f"Video clip {clip.clip_id} references non-video media.")
            if (
                asset.get("duration_frames") != clip.source_duration_frames
                or asset.get("fps_num") != clip.source_fps_num
                or asset.get("fps_den") != clip.source_fps_den
            ):
                raise MediaError(
                    f"Video metadata differs from media manifest for clip {clip.clip_id}."
                )
        else:
            if asset["media_type"] not in {"video", "audio"}:
                raise MediaError(f"Audio clip {clip.clip_id} references unsupported media.")
            stream_index, stream = _audio_stream(
                asset,
                clip.source_stream_id,
                clip.media_id,
            )
            if (
                stream["sample_rate"] != clip.source_sample_rate
                or stream["duration_samples"] != clip.source_duration_samples
            ):
                raise MediaError(
                    f"Audio stream metadata differs from manifest for clip {clip.clip_id}."
                )
            streams[(clip.media_id, clip.source_stream_id)] = (stream_index, stream)
    return streams


def _file_node(
    parent: ET.Element,
    *,
    file_id: str,
    media_id: str,
    asset: Mapping[str, Any],
    path: Path,
    sequence: TimelineSequence,
) -> None:
    node = ET.SubElement(parent, "file", {"id": file_id})
    ET.SubElement(node, "name").text = path.name
    if asset["media_type"] == "video":
        fps_num = asset.get("fps_num")
        fps_den = asset.get("fps_den")
        duration = asset.get("duration_frames")
        if (
            not isinstance(fps_num, int)
            or isinstance(fps_num, bool)
            or fps_num <= 0
            or not isinstance(fps_den, int)
            or isinstance(fps_den, bool)
            or fps_den <= 0
            or not isinstance(duration, int)
            or isinstance(duration, bool)
            or duration <= 0
        ):
            raise MediaError(f"Incomplete video file metadata for media ID: {media_id}")
        _rate(node, fps_num, fps_den)
        ET.SubElement(node, "duration").text = str(duration)
        video_media = ET.SubElement(node, "media")
        video_node = ET.SubElement(video_media, "video")
        characteristics = ET.SubElement(video_node, "samplecharacteristics")
        ET.SubElement(characteristics, "width").text = str(sequence.width)
        ET.SubElement(characteristics, "height").text = str(sequence.height)
        _rate(characteristics, fps_num, fps_den)
        stream_entries = asset.get("audio_streams", [])
        if not isinstance(stream_entries, list):
            raise MediaError(f"Invalid embedded audio stream metadata: {media_id}")
        if stream_entries:
            max_channels = 1
            first_sample_rate: int | None = None
            for stream in stream_entries:
                if not isinstance(stream, dict):
                    raise MediaError(
                        f"Invalid embedded audio stream metadata: {media_id}"
                    )
                sample_rate = stream.get("sample_rate")
                channels = stream.get("channels")
                duration_samples = stream.get("duration_samples")
                if (
                    not isinstance(sample_rate, int)
                    or isinstance(sample_rate, bool)
                    or sample_rate <= 0
                    or not isinstance(channels, int)
                    or isinstance(channels, bool)
                    or channels <= 0
                    or not isinstance(duration_samples, int)
                    or isinstance(duration_samples, bool)
                    or duration_samples <= 0
                ):
                    raise MediaError(
                        f"Incomplete embedded audio stream metadata: {media_id}"
                    )
                if first_sample_rate is None:
                    first_sample_rate = sample_rate
                max_channels = max(max_channels, channels)
            embedded_audio = ET.SubElement(video_media, "audio")
            audio_characteristics = ET.SubElement(
                embedded_audio, "samplecharacteristics"
            )
            ET.SubElement(audio_characteristics, "samplerate").text = str(
                first_sample_rate
            )
            ET.SubElement(embedded_audio, "channelcount").text = str(max_channels)
    else:
        stream_entries = asset.get("audio_streams")
        if not isinstance(stream_entries, list) or not stream_entries:
            raise MediaError(f"Audio file has no stream metadata: {media_id}")
        durations: list[int] = []
        max_channels = 1
        for stream in stream_entries:
            if not isinstance(stream, dict):
                raise MediaError(f"Invalid audio stream metadata for media ID: {media_id}")
            rate = stream.get("sample_rate")
            channels = stream.get("channels")
            samples = stream.get("duration_samples")
            if (
                not isinstance(rate, int)
                or isinstance(rate, bool)
                or rate <= 0
                or not isinstance(channels, int)
                or isinstance(channels, bool)
                or channels <= 0
                or not isinstance(samples, int)
                or isinstance(samples, bool)
                or samples <= 0
            ):
                raise MediaError(f"Incomplete audio file metadata for media ID: {media_id}")
            durations.append(
                _round_fraction_half_up(
                    Fraction(samples * sequence.fps_num, rate * sequence.fps_den)
                )
            )
            max_channels = max(max_channels, channels)
        _rate(node, sequence.fps_num, sequence.fps_den)
        ET.SubElement(node, "duration").text = str(max(durations))
        audio_media = ET.SubElement(ET.SubElement(node, "media"), "audio")
        characteristics = ET.SubElement(audio_media, "samplecharacteristics")
        ET.SubElement(characteristics, "samplerate").text = str(stream_entries[0]["sample_rate"])
        ET.SubElement(audio_media, "channelcount").text = str(max_channels)
    ET.SubElement(node, "pathurl").text = path.as_uri()


def _video_clipitem(
    parent: ET.Element,
    clip: VideoClip,
    *,
    sequence: TimelineSequence,
    asset: Mapping[str, Any],
    path: Path,
    file_id: str,
    item_number: int,
) -> None:
    if clip.opacity != 1.0 or clip.color_look is not None:
        raise MediaError(
            f"Video clip {clip.clip_id} uses unsupported opacity/color settings in FCP7 XML."
        )
    source_in = _source_frame_to_sequence_frame(
        clip.source_in_frames,
        source_fps_num=clip.source_fps_num,
        source_fps_den=clip.source_fps_den,
        sequence=sequence,
    )
    source_represented = int(
        Fraction(
            source_in * clip.source_fps_num * sequence.fps_den,
            clip.source_fps_den * sequence.fps_num,
        )
    )
    offset = clip.source_in_frames - source_represented
    item = ET.SubElement(parent, "clipitem", {"id": f"v3-clipitem-{item_number}"})
    ET.SubElement(item, "name").text = path.name
    ET.SubElement(item, "duration").text = str(clip.record_duration_frames)
    _rate(item, sequence.fps_num, sequence.fps_den)
    ET.SubElement(item, "start").text = str(clip.record_in_frames)
    ET.SubElement(item, "end").text = str(clip.record_out_frames)
    ET.SubElement(item, "in").text = str(source_in)
    ET.SubElement(item, "out").text = str(source_in + clip.record_duration_frames)
    if offset:
        ET.SubElement(item, "mixedratesoffset").text = str(offset)
    ET.SubElement(item, "enabled").text = "TRUE" if clip.enabled else "FALSE"
    source_track = ET.SubElement(item, "sourcetrack")
    ET.SubElement(source_track, "mediatype").text = "video"
    ET.SubElement(source_track, "trackindex").text = "1"
    _file_node(
        item,
        file_id=file_id,
        media_id=clip.media_id,
        asset=asset,
        path=path,
        sequence=sequence,
    )
    ET.SubElement(item, "logginginfo")
    ET.SubElement(item, "labels")


def _transition_item(
    parent: ET.Element,
    transition: TimelineTransition,
    *,
    first: VideoClip,
    second: VideoClip,
    sequence: TimelineSequence,
) -> None:
    if transition.kind != "dissolve":
        raise MediaError(
            f"FCP7 V3 XML currently supports dissolve transitions only: {transition.kind}"
        )
    start = second.record_in_frames
    end = first.record_out_frames
    if end - start != transition.duration_frames:
        raise MediaError(
            f"Transition {transition.transition_id} overlap does not match its duration."
        )
    item = ET.SubElement(parent, "transitionitem")
    ET.SubElement(item, "start").text = str(start)
    ET.SubElement(item, "end").text = str(end)
    ET.SubElement(item, "alignment").text = transition.alignment
    effect = ET.SubElement(item, "effect")
    ET.SubElement(effect, "name").text = "Cross Dissolve"
    ET.SubElement(effect, "effectid").text = "Cross Dissolve"
    ET.SubElement(effect, "effectcategory").text = "Video Transition"
    ET.SubElement(effect, "mediatype").text = "video"
    ET.SubElement(effect, "effecttype").text = "transition"
    ET.SubElement(effect, "wipecode").text = "0"
    ET.SubElement(effect, "wipeaccuracy").text = "100"
    ET.SubElement(effect, "startratio").text = "0"
    ET.SubElement(effect, "endratio").text = "1"
    ET.SubElement(effect, "reverse").text = "FALSE"
    _rate(item, sequence.fps_num, sequence.fps_den)


def _audio_clipitem(
    parent: ET.Element,
    clip: AudioClip,
    *,
    sequence: TimelineSequence,
    asset: Mapping[str, Any],
    path: Path,
    file_id: str,
    source_track_index: int,
    item_number: int,
    track: TimelineTrack,
) -> None:
    if (
        clip.gain_db != 0.0
        or clip.pan != 0.0
        or clip.fade_in_frames != 0
        or clip.fade_out_frames != 0
    ):
        raise MediaError(
            f"Audio clip {clip.clip_id} uses gain/pan/fades not yet supported by FCP7 V3 XML."
        )
    item = ET.SubElement(parent, "clipitem", {"id": f"v3-audio-clipitem-{item_number}"})
    ET.SubElement(item, "name").text = path.name
    ET.SubElement(item, "duration").text = str(clip.record_duration_frames)
    _rate(item, sequence.fps_num, sequence.fps_den)
    ET.SubElement(item, "start").text = str(clip.record_in_frames)
    ET.SubElement(item, "end").text = str(clip.record_out_frames)
    source_in = _sample_to_sequence_frame(
        clip.source_in_samples,
        sample_rate=clip.source_sample_rate,
        sequence=sequence,
    )
    ET.SubElement(item, "in").text = str(source_in)
    ET.SubElement(item, "out").text = str(source_in + clip.record_duration_frames)
    enabled = track.enabled and not track.muted and not clip.muted
    ET.SubElement(item, "enabled").text = "TRUE" if enabled else "FALSE"
    source_track = ET.SubElement(item, "sourcetrack")
    ET.SubElement(source_track, "mediatype").text = "audio"
    ET.SubElement(source_track, "trackindex").text = str(source_track_index)
    _file_node(
        item,
        file_id=file_id,
        media_id=clip.media_id,
        asset=asset,
        path=path,
        sequence=sequence,
    )
    ET.SubElement(item, "logginginfo")
    ET.SubElement(item, "labels")


def build_fcp7_xml_v3(
    timeline: TimelineV3,
    media_paths: Mapping[str, str | Path],
    *,
    media_manifest: Mapping[str, Any],
    sequence_name: str = "KARIMOV PRODUCTION",
) -> str:
    """Serialize a validated Timeline V3 and its media manifest to FCP7 XML.

    Source paths must already have been authorized by the caller. This pure
    serializer checks that paths are absolute but does not open or stat them.
    Unsupported transition/effect/audio-control settings fail closed.
    """
    if not sequence_name.strip():
        raise MediaError("Sequence name must not be empty.")
    assets = _manifest_assets(media_manifest)
    media_ids = {clip.media_id for clip in timeline.clips}
    paths = _resolve_media_paths(media_ids, media_paths)
    streams = _validate_media_for_clips(timeline, assets)

    tracks_by_type: dict[str, list[TimelineTrack]] = {
        "VIDEO": sorted(
            (track for track in timeline.tracks if track.media_type == "VIDEO"),
            key=lambda track: track.index,
        ),
        "AUDIO": sorted(
            (track for track in timeline.tracks if track.media_type == "AUDIO"),
            key=lambda track: track.index,
        ),
    }
    for media_type, tracks in tracks_by_type.items():
        indices = [track.index for track in tracks]
        if indices != list(range(1, len(indices) + 1)):
            raise MediaError(f"{media_type} track indices must be contiguous and start at one.")
        for track in tracks:
            if media_type == "AUDIO" and (track.gain_db != 0.0 or track.pan != 0.0):
                raise MediaError(
                    f"Audio track {track.track_id} gain/pan is not yet supported by FCP7 V3 XML."
                )

    clips_by_track: dict[str, list[VideoClip | AudioClip]] = {
        track.track_id: sorted(
            (clip for clip in timeline.clips if clip.track_id == track.track_id),
            key=lambda clip: (clip.record_in_frames, clip.record_out_frames, clip.clip_id),
        )
        for track in timeline.tracks
    }
    video_clips = {clip.clip_id: clip for clip in timeline.clips if isinstance(clip, VideoClip)}
    transitions_by_from = {
        transition.from_clip_id: transition for transition in timeline.transitions
    }
    file_ids = {
        media_id: f"v3-file-{index}" for index, media_id in enumerate(sorted(media_ids), start=1)
    }

    root = ET.Element("xmeml", {"version": "5"})
    sequence_node = ET.SubElement(root, "sequence", {"id": "v3-sequence-1"})
    ET.SubElement(sequence_node, "name").text = sequence_name
    ET.SubElement(sequence_node, "duration").text = str(timeline.total_frames)
    _rate(sequence_node, timeline.sequence.fps_num, timeline.sequence.fps_den)

    timecode = ET.SubElement(sequence_node, "timecode")
    _rate(timecode, timeline.sequence.fps_num, timeline.sequence.fps_den)
    ET.SubElement(timecode, "string").text = "00:00:00:00"
    ET.SubElement(timecode, "frame").text = "0"
    is_drop_frame = timeline.sequence.fps_num == 30000 and timeline.sequence.fps_den == 1001
    ET.SubElement(timecode, "displayformat").text = "DF" if is_drop_frame else "NDF"

    media_node = ET.SubElement(sequence_node, "media")
    video_node = ET.SubElement(media_node, "video")
    video_format = ET.SubElement(video_node, "format")
    video_characteristics = ET.SubElement(video_format, "samplecharacteristics")
    ET.SubElement(video_characteristics, "width").text = str(timeline.sequence.width)
    ET.SubElement(video_characteristics, "height").text = str(timeline.sequence.height)
    _rate(
        video_characteristics,
        timeline.sequence.fps_num,
        timeline.sequence.fps_den,
    )

    item_number = 0
    for track in tracks_by_type["VIDEO"]:
        xml_track = ET.SubElement(video_node, "track")
        for clip in clips_by_track[track.track_id]:
            if not isinstance(clip, VideoClip):
                raise MediaError(f"Non-video clip found on VIDEO track {track.track_id}.")
            item_number += 1
            _video_clipitem(
                xml_track,
                clip,
                sequence=timeline.sequence,
                asset=assets[clip.media_id],
                path=paths[clip.media_id],
                file_id=file_ids[clip.media_id],
                item_number=item_number,
            )
            transition = transitions_by_from.get(clip.clip_id)
            if transition is not None:
                second = video_clips[transition.to_clip_id]
                _transition_item(
                    xml_track,
                    transition,
                    first=clip,
                    second=second,
                    sequence=timeline.sequence,
                )
        ET.SubElement(xml_track, "enabled").text = "TRUE" if track.enabled else "FALSE"
        ET.SubElement(xml_track, "locked").text = "TRUE" if track.locked else "FALSE"

    if tracks_by_type["AUDIO"]:
        audio_node = ET.SubElement(media_node, "audio")
        max_channels = max(
            (
                stream.get("channels", 1)
                for asset in assets.values()
                for stream in asset.get("audio_streams", [])
                if isinstance(stream, dict)
            ),
            default=2,
        )
        ET.SubElement(audio_node, "numOutputChannels").text = str(max(2, max_channels))
        audio_format = ET.SubElement(audio_node, "format")
        audio_characteristics = ET.SubElement(audio_format, "samplecharacteristics")
        ET.SubElement(audio_characteristics, "depth").text = "16"
        ET.SubElement(audio_characteristics, "samplerate").text = str(
            timeline.sequence.audio_sample_rate
        )
        audio_item_number = 0
        for track in tracks_by_type["AUDIO"]:
            xml_track = ET.SubElement(audio_node, "track")
            for clip in clips_by_track[track.track_id]:
                if not isinstance(clip, AudioClip):
                    raise MediaError(f"Non-audio clip found on AUDIO track {track.track_id}.")
                source_track_index, _ = streams[(clip.media_id, clip.source_stream_id)]
                audio_item_number += 1
                _audio_clipitem(
                    xml_track,
                    clip,
                    sequence=timeline.sequence,
                    asset=assets[clip.media_id],
                    path=paths[clip.media_id],
                    file_id=file_ids[clip.media_id],
                    source_track_index=source_track_index,
                    item_number=audio_item_number,
                    track=track,
                )
            ET.SubElement(xml_track, "enabled").text = (
                "TRUE" if track.enabled and not track.muted else "FALSE"
            )
            ET.SubElement(xml_track, "locked").text = "TRUE" if track.locked else "FALSE"

    return ET.tostring(root, encoding="unicode", xml_declaration=True)


__all__ = ["build_fcp7_xml_v3"]

