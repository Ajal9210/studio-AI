"""Pure FCP7 XML serialization for validated EDL models.

This module builds XML text only. It never opens media or writes files.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path, PureWindowsPath
from xml.etree import ElementTree as ET

from wedding_editor.core.errors import MediaError
from wedding_editor.core.models import EDL, TimelineItem


@dataclass(frozen=True, slots=True)
class AudioStreamInfo:
    """Validated audio-stream metadata supplied by the read-only media index."""

    track_index: int
    sample_rate: int
    channels: int
    duration_samples: int
    start_offset_samples: int = 0

    def __post_init__(self) -> None:
        values = (self.track_index, self.sample_rate, self.channels, self.duration_samples)
        if any(
            not isinstance(value, int) or isinstance(value, bool) or value <= 0
            for value in values
        ):
            raise ValueError(
                "Audio stream indices, rates, channels and duration must be positive integers."
            )
        if (
            not isinstance(self.start_offset_samples, int)
            or isinstance(self.start_offset_samples, bool)
        ):
            raise ValueError("Audio stream start offset must be an integer.")
        if self.start_offset_samples != 0:
            raise ValueError("Non-zero audio stream start offsets are not supported yet.")

def _rate(parent: ET.Element, numerator: int, denominator: int) -> None:
    """Encode a frame rate using the XMEML integer timebase and NTSC flag."""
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


def _validate_item(item: TimelineItem) -> None:
    if item.kind != "VIDEO":
        raise MediaError(f"FCP7 XML exporter currently supports VIDEO only: {item.kind}")
    if item.speed != 1.0:
        raise MediaError("FCP7 XML exporter does not yet support retimed clips.")
    if item.track != 1:
        raise MediaError("FCP7 XML exporter currently supports video track 1 only.")
    if item.transition_in.kind != "cut" or item.transition_out.kind != "cut":
        raise MediaError("FCP7 XML exporter currently supports cut transitions only.")


def _to_sequence_frame(
    source_frame: int,
    *,
    source_num: int,
    source_den: int,
    sequence_num: int,
    sequence_den: int,
) -> int:
    """Convert a source-frame boundary to the sequence timebase, rounding down."""
    return source_frame * sequence_num * source_den // (source_num * sequence_den)


def _mixed_rates_offset(item: TimelineItem, edl: EDL) -> int:
    """Preserve a source in-point that falls between sequence-frame boundaries."""
    sequence_in = _to_sequence_frame(
        item.src_in_frames,
        source_num=item.src_fps_num,
        source_den=item.src_fps_den,
        sequence_num=edl.sequence.sequence_fps_num,
        sequence_den=edl.sequence.sequence_fps_den,
    )
    represented_source_in = (
        sequence_in
        * item.src_fps_num
        * edl.sequence.sequence_fps_den
        // (item.src_fps_den * edl.sequence.sequence_fps_num)
    )
    return item.src_in_frames - represented_source_in



def _round_fraction_half_up(value: Fraction) -> int:
    """Round a non-negative rational value to the nearest integer."""
    if value < 0:
        raise MediaError("Audio sample position cannot be negative.")
    return (2 * value.numerator + value.denominator) // (2 * value.denominator)


def _validate_audio_streams(
    edl: EDL,
    media_ids: set[str],
    audio_streams: dict[str, tuple[AudioStreamInfo, ...]] | None,
) -> dict[str, tuple[AudioStreamInfo, ...]]:
    """Validate stream metadata and prove every selected clip fits its audio stream."""
    if audio_streams is None:
        return {}
    unknown_ids = set(audio_streams) - media_ids
    if unknown_ids:
        raise MediaError(
            "Audio metadata references unknown media IDs: "
            + ", ".join(sorted(unknown_ids))
        )
    validated: dict[str, tuple[AudioStreamInfo, ...]] = {}
    for media_id in media_ids:
        if media_id not in audio_streams:
            raise MediaError(f"Missing audio stream metadata for media ID: {media_id}")
        streams = tuple(audio_streams[media_id])
        if any(not isinstance(stream, AudioStreamInfo) for stream in streams):
            raise MediaError(f"Invalid audio stream metadata for media ID: {media_id}")
        indices = [stream.track_index for stream in streams]
        if len(indices) != len(set(indices)):
            raise MediaError(f"Duplicate audio track index for media ID: {media_id}")
        validated[media_id] = streams
        for item in (clip for clip in edl.items if clip.media_id == media_id):
            for stream in streams:
                source_in = _round_fraction_half_up(
                    Fraction(
                        item.src_in_frames * stream.sample_rate * item.src_fps_den,
                        item.src_fps_num,
                    )
                )
                source_out = _round_fraction_half_up(
                    Fraction(
                        item.src_out_frames * stream.sample_rate * item.src_fps_den,
                        item.src_fps_num,
                    )
                )
                if source_out > stream.duration_samples:
                    raise MediaError(
                        f"Audio stream {stream.track_index} is shorter than selected video range "
                        f"for media ID: {media_id}"
                    )
                if source_in < 0:
                    raise MediaError(f"Invalid audio in-point for media ID: {media_id}")
    return validated

def build_fcp7_xml(
    edl: EDL,
    media_paths: dict[str, str | Path],
    *,
    media_durations: dict[str, int],
    sequence_name: str = "AI Editor",
    music_path: str | Path | None = None,
    music_duration_frames: int | None = None,
    audio_streams: dict[str, tuple[AudioStreamInfo, ...]] | None = None,
) -> str:
    """Serialize an EDL to FCP7 XML.

    media_durations must contain each source file's full duration in source
    frames. The exporter deliberately does not infer full-file duration from a
    clip's trimmed out-point.
    """
    if not edl.items:
        raise MediaError("Cannot export an empty EDL.")
    if not sequence_name.strip():
        raise MediaError("Sequence name must not be empty.")

    if music_path is not None:
        music_file = Path(music_path)
        if not music_file.is_absolute():
            raise MediaError("Music source path must be absolute.")
        if not music_file.is_file():
            raise MediaError("Music source file does not exist.")
        if music_duration_frames is None or music_duration_frames <= 0:
            raise MediaError("Music duration in sequence frames is required.")
    elif music_duration_frames is not None:
        raise MediaError("Music duration was supplied without a music source path.")

    resolved: dict[str, Path | PureWindowsPath] = {}
    durations: dict[str, int] = {}
    for item in edl.items:
        _validate_item(item)
        raw_path = media_paths.get(item.media_id)
        if raw_path is None:
            raise MediaError(f"Missing source path for media ID: {item.media_id}")
        windows_path = PureWindowsPath(str(raw_path))
        if windows_path.is_absolute():
            path: Path | PureWindowsPath = windows_path
        else:
            posix_path = Path(raw_path)
            if not posix_path.is_absolute():
                raise MediaError(f"Source path must be absolute: {raw_path}")
            path = posix_path

        duration = media_durations.get(item.media_id)
        if duration is None:
            raise MediaError(f"Missing full source duration for media ID: {item.media_id}")
        if duration <= 0 or duration < item.src_out_frames:
            raise MediaError(
                f"Invalid full source duration for media ID {item.media_id}: {duration}"
            )

        previous_path = resolved.get(item.media_id)
        if previous_path is not None and previous_path != path:
            raise MediaError(f"Conflicting source paths for media ID: {item.media_id}")
        previous_duration = durations.get(item.media_id)
        if previous_duration is not None and previous_duration != duration:
            raise MediaError(f"Conflicting source durations for media ID: {item.media_id}")
        resolved[item.media_id] = path
        durations[item.media_id] = duration

    validated_audio_streams = _validate_audio_streams(edl, set(resolved), audio_streams)

    sequence = edl.sequence
    root = ET.Element("xmeml", {"version": "5"})
    seq = ET.SubElement(root, "sequence", {"id": "sequence-1"})
    ET.SubElement(seq, "name").text = sequence_name
    ET.SubElement(seq, "duration").text = str(edl.total_frames)
    _rate(seq, sequence.sequence_fps_num, sequence.sequence_fps_den)

    timecode = ET.SubElement(seq, "timecode")
    _rate(timecode, sequence.sequence_fps_num, sequence.sequence_fps_den)
    ET.SubElement(timecode, "string").text = "00:00:00:00"
    ET.SubElement(timecode, "frame").text = "0"
    is_2997 = sequence.sequence_fps_num == 30000 and sequence.sequence_fps_den == 1001
    ET.SubElement(timecode, "displayformat").text = "DF" if is_2997 else "NDF"

    media = ET.SubElement(seq, "media")
    video = ET.SubElement(media, "video")
    format_node = ET.SubElement(video, "format")
    sample = ET.SubElement(format_node, "samplecharacteristics")
    ET.SubElement(sample, "width").text = str(sequence.width)
    ET.SubElement(sample, "height").text = str(sequence.height)
    _rate(sample, sequence.sequence_fps_num, sequence.sequence_fps_den)

    track = ET.SubElement(video, "track")
    file_ids: dict[str, str] = {}
    for index, item in enumerate(edl.items, start=1):
        source = resolved[item.media_id]
        file_id = file_ids.setdefault(item.media_id, f"file-{item.media_id}")
        clip = ET.SubElement(track, "clipitem", {"id": f"clipitem-{index}"})
        ET.SubElement(clip, "name").text = source.name
        ET.SubElement(clip, "duration").text = str(item.record_duration_frames)
        _rate(clip, sequence.sequence_fps_num, sequence.sequence_fps_den)
        ET.SubElement(clip, "start").text = str(item.rec_in_frames)
        ET.SubElement(clip, "end").text = str(item.rec_out_frames)

        sequence_in = _to_sequence_frame(
            item.src_in_frames,
            source_num=item.src_fps_num,
            source_den=item.src_fps_den,
            sequence_num=sequence.sequence_fps_num,
            sequence_den=sequence.sequence_fps_den,
        )
        sequence_out = sequence_in + item.record_duration_frames
        ET.SubElement(clip, "in").text = str(sequence_in)
        ET.SubElement(clip, "out").text = str(sequence_out)
        offset = _mixed_rates_offset(item, edl)
        if offset:
            ET.SubElement(clip, "mixedratesoffset").text = str(offset)
        ET.SubElement(clip, "enabled").text = "TRUE"

        file_node = ET.SubElement(clip, "file", {"id": file_id})
        ET.SubElement(file_node, "name").text = source.name
        _rate(file_node, item.src_fps_num, item.src_fps_den)
        ET.SubElement(file_node, "duration").text = str(durations[item.media_id])
        ET.SubElement(file_node, "pathurl").text = source.as_uri()
        ET.SubElement(clip, "logginginfo")
        ET.SubElement(clip, "labels")

    ET.SubElement(track, "enabled").text = "TRUE"
    ET.SubElement(track, "locked").text = "FALSE"

    audio_track_indices = sorted(
        {
            stream.track_index
            for streams in validated_audio_streams.values()
            for stream in streams
        }
    )
    if audio_track_indices or (music_path is not None and music_duration_frames is not None):
        audio = ET.SubElement(media, "audio")
        max_channels = max(
            (
                stream.channels
                for streams in validated_audio_streams.values()
                for stream in streams
            ),
            default=2,
        )
        ET.SubElement(audio, "numOutputChannels").text = str(max(2, max_channels))
        audio_format = ET.SubElement(audio, "format")
        audio_sample = ET.SubElement(audio_format, "samplecharacteristics")
        ET.SubElement(audio_sample, "depth").text = "16"
        ET.SubElement(audio_sample, "samplerate").text = str(sequence.audio_rate)

        for track_index in audio_track_indices:
            audio_track = ET.SubElement(audio, "track")
            for index, item in enumerate(edl.items, start=1):
                stream = next(
                    (
                        candidate
                        for candidate in validated_audio_streams.get(item.media_id, ())
                        if candidate.track_index == track_index
                    ),
                    None,
                )
                if stream is None:
                    continue
                source = resolved[item.media_id]
                file_id = file_ids[item.media_id]
                sequence_in = _to_sequence_frame(
                    item.src_in_frames,
                    source_num=item.src_fps_num,
                    source_den=item.src_fps_den,
                    sequence_num=sequence.sequence_fps_num,
                    sequence_den=sequence.sequence_fps_den,
                )
                sequence_out = sequence_in + item.record_duration_frames
                audio_clip = ET.SubElement(
                    audio_track, "clipitem",
                    {"id": f"audio-clipitem-{track_index}-{index}"},
                )
                ET.SubElement(audio_clip, "name").text = source.name
                ET.SubElement(audio_clip, "duration").text = str(item.record_duration_frames)
                _rate(audio_clip, sequence.sequence_fps_num, sequence.sequence_fps_den)
                ET.SubElement(audio_clip, "start").text = str(item.rec_in_frames)
                ET.SubElement(audio_clip, "end").text = str(item.rec_out_frames)
                ET.SubElement(audio_clip, "in").text = str(sequence_in)
                ET.SubElement(audio_clip, "out").text = str(sequence_out)
                ET.SubElement(audio_clip, "enabled").text = "TRUE"
                source_track = ET.SubElement(audio_clip, "sourcetrack")
                ET.SubElement(source_track, "mediatype").text = "audio"
                ET.SubElement(source_track, "trackindex").text = str(stream.track_index)
                audio_file = ET.SubElement(audio_clip, "file", {"id": file_id})
                ET.SubElement(audio_file, "name").text = source.name
                _rate(audio_file, item.src_fps_num, item.src_fps_den)
                ET.SubElement(audio_file, "duration").text = str(durations[item.media_id])
                ET.SubElement(audio_file, "pathurl").text = source.as_uri()
                ET.SubElement(audio_clip, "logginginfo")
                ET.SubElement(audio_clip, "labels")
            ET.SubElement(audio_track, "enabled").text = "TRUE"
            ET.SubElement(audio_track, "locked").text = "FALSE"

        if music_path is not None and music_duration_frames is not None:
            music_file = Path(music_path)
            audio_track = ET.SubElement(audio, "track")
            music_clip_frames = min(edl.total_frames, music_duration_frames)
            music_clip = ET.SubElement(
                audio_track, "clipitem", {"id": "music-clipitem-1"}
            )
            ET.SubElement(music_clip, "name").text = music_file.name
            ET.SubElement(music_clip, "duration").text = str(music_clip_frames)
            _rate(music_clip, sequence.sequence_fps_num, sequence.sequence_fps_den)
            ET.SubElement(music_clip, "start").text = "0"
            ET.SubElement(music_clip, "end").text = str(music_clip_frames)
            ET.SubElement(music_clip, "in").text = "0"
            ET.SubElement(music_clip, "out").text = str(music_clip_frames)
            ET.SubElement(music_clip, "enabled").text = "TRUE"
            source_track = ET.SubElement(music_clip, "sourcetrack")
            ET.SubElement(source_track, "mediatype").text = "audio"
            ET.SubElement(source_track, "trackindex").text = "1"
            music_node = ET.SubElement(music_clip, "file", {"id": "file-music"})
            ET.SubElement(music_node, "name").text = music_file.name
            _rate(music_node, sequence.sequence_fps_num, sequence.sequence_fps_den)
            ET.SubElement(music_node, "duration").text = str(music_duration_frames)
            ET.SubElement(music_node, "pathurl").text = music_file.as_uri()
            ET.SubElement(music_clip, "logginginfo")
            ET.SubElement(music_clip, "labels")
            ET.SubElement(audio_track, "enabled").text = "TRUE"
            ET.SubElement(audio_track, "locked").text = "FALSE"
    return ET.tostring(root, encoding="unicode", xml_declaration=True)




