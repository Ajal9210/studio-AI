"""Fail-closed adapter from editable project timelines to export EDL V3."""

from __future__ import annotations

from collections.abc import Mapping
from fractions import Fraction
from typing import Literal, cast

from pydantic import ValidationError

from wedding_editor.core.errors import MediaError
from wedding_editor.core.timeline_models import (
    AudioStream,
    ClipKind,
    MediaAsset,
    TimelineProject,
    TrackKind,
)
from wedding_editor.core.timeline_models import (
    TimelineClip as ProjectClip,
)
from wedding_editor.core.timeline_models import (
    TimelineTrack as ProjectTrack,
)
from wedding_editor.core.timeline_models import (
    TransitionKind as ProjectTransitionKind,
)
from wedding_editor.core.timeline_v3 import (
    AudioClip as ExportAudioClip,
)
from wedding_editor.core.timeline_v3 import (
    AudioRole,
    ColorLook,
    TransitionEffect,
)
from wedding_editor.core.timeline_v3 import (
    TimelineSequence as ExportSequence,
)
from wedding_editor.core.timeline_v3 import (
    TimelineTrack as ExportTrack,
)
from wedding_editor.core.timeline_v3 import (
    TimelineTransition as ExportTransition,
)
from wedding_editor.core.timeline_v3 import (
    TimelineV3 as ExportTimeline,
)
from wedding_editor.core.timeline_v3 import (
    VideoClip as ExportVideoClip,
)

_TRACK_MAPPING: dict[
    TrackKind,
    tuple[
        Literal["VIDEO", "AUDIO"],
        Literal[
            "MAIN_VIDEO", "BROLL", "OVERLAY", "TITLE",
            "ORIGINAL_AUDIO", "VOICEOVER", "MUSIC", "SFX",
        ],
    ],
] = {
    TrackKind.VIDEO: ("VIDEO", "MAIN_VIDEO"),
    TrackKind.VIDEO_OVERLAY: ("VIDEO", "BROLL"),
    TrackKind.AUDIO_SOURCE: ("AUDIO", "ORIGINAL_AUDIO"),
    TrackKind.AUDIO_DIALOGUE: ("AUDIO", "VOICEOVER"),
    TrackKind.AUDIO_MUSIC: ("AUDIO", "MUSIC"),
    TrackKind.AUDIO_SFX: ("AUDIO", "SFX"),
}

_COLOR_KEYS = {"exposure", "contrast", "saturation", "temperature", "tint", "intensity"}
_TRANSITION_MAPPING: dict[ProjectTransitionKind, TransitionEffect] = {
    ProjectTransitionKind.DISSOLVE: "dissolve",
    ProjectTransitionKind.FADE_FROM_BLACK: "fade_from_black",
    ProjectTransitionKind.FADE_TO_BLACK: "fade_to_black",
    ProjectTransitionKind.WHIP_PAN: "whip_pan",
    ProjectTransitionKind.ZOOM_BLUR: "zoom_blur",
    ProjectTransitionKind.GLITCH: "glitch",
    ProjectTransitionKind.FILM_BURN: "film_burn",
}


def _sequence_frames_to_source_frames(
    sequence_frames: int,
    *,
    source_fps_num: int,
    source_fps_den: int,
    sequence_fps_num: int,
    sequence_fps_den: int,
) -> int:
    source_frames = Fraction(
        sequence_frames * source_fps_num * sequence_fps_den,
        source_fps_den * sequence_fps_num,
    )
    return int(source_frames + Fraction(1, 2))


def _sequence_frames_to_samples(
    sequence_frames: int,
    *,
    sample_rate: int,
    sequence_fps_num: int,
    sequence_fps_den: int,
) -> int:
    samples = Fraction(
        sequence_frames * sample_rate * sequence_fps_den,
        sequence_fps_num,
    )
    return int(samples + Fraction(1, 2))


def _asset_for_clip(media: Mapping[str, MediaAsset], clip: ProjectClip) -> MediaAsset:
    if clip.media_id is None:
        raise MediaError(f"Clip {clip.clip_id} has no source media.")
    asset = media.get(clip.media_id)
    if asset is None:
        raise MediaError(f"Clip {clip.clip_id} references unknown media {clip.media_id}.")
    return asset


def _color_look(clip: ProjectClip) -> ColorLook | None:
    if clip.color is None:
        return None
    if clip.color.support not in {"native", "approximated"}:
        raise MediaError(
            f"Color look {clip.color.look_id} has not been resolved for export."
        )
    if clip.color.resolved_parameters is None:
        raise MediaError(f"Color look {clip.color.look_id} has no resolved parameters.")
    try:
        version = int(clip.color.version)
    except ValueError as exc:
        raise MediaError(f"Unsupported color look version: {clip.color.version}") from exc
    values: dict[str, float] = {}
    for parameter in clip.color.resolved_parameters:
        if parameter.key not in _COLOR_KEYS:
            raise MediaError(f"Unsupported color parameter: {parameter.key}")
        if isinstance(parameter.value, bool) or not isinstance(parameter.value, (int, float)):
            raise MediaError(f"Color parameter must be numeric: {parameter.key}")
        if parameter.key in values:
            raise MediaError(f"Duplicate color parameter: {parameter.key}")
        values[parameter.key] = float(parameter.value)
    return ColorLook(
        look_id=clip.color.look_id,
        schema_version=version,
        exposure=values.get("exposure", 0.0),
        contrast=values.get("contrast", 0.0),
        saturation=values.get("saturation", 1.0),
        temperature=values.get("temperature", 0.0),
        tint=values.get("tint", 0.0),
        intensity=values.get("intensity", 1.0),
    )


def _validate_transform(clip: ProjectClip) -> float:
    if clip.transform is None:
        return 1.0
    transform = clip.transform
    if (
        transform.position_x != 0.0
        or transform.position_y != 0.0
        or transform.scale_x != 1.0
        or transform.scale_y != 1.0
        or transform.rotation_degrees != 0.0
        or transform.anchor_x != 0.5
        or transform.anchor_y != 0.5
    ):
        raise MediaError(
            f"Clip {clip.clip_id} uses transform parameters not yet supported by EDL V3."
        )
    return transform.opacity


def _track_index(track: ProjectTrack, tracks: tuple[ProjectTrack, ...]) -> int:
    media_type, _ = _TRACK_MAPPING[track.kind]
    peers = sorted(
        (
            item for item in tracks
            if item.kind in _TRACK_MAPPING and _TRACK_MAPPING[item.kind][0] == media_type
        ),
        key=lambda item: (item.order, item.track_id),
    )
    orders = [item.order for item in peers]
    if len(orders) != len(set(orders)):
        raise MediaError(f"Duplicate track order for media type {media_type}.")
    return next(
        index
        for index, item in enumerate(peers, start=1)
        if item.track_id == track.track_id
    )


def project_to_edl_v3(
    project: TimelineProject,
    *,
    audio_stream_durations_samples: Mapping[tuple[str, str], int] | None = None,
) -> ExportTimeline:
    """Convert a supported project subset into a strict, export-ready EDL V3.

    Unsupported project features fail closed. No media is opened and no file is
    written by this adapter.
    """
    audio_durations = audio_stream_durations_samples or {}
    media_by_id = {asset.media_id: asset for asset in project.media}
    project_tracks = tuple(project.tracks)
    export_tracks: list[ExportTrack] = []

    for track in project_tracks:
        mapping = _TRACK_MAPPING.get(track.kind)
        if mapping is None:
            raise MediaError(f"Track kind is not supported by EDL V3: {track.kind.value}")
        media_type, role = mapping
        if media_type == "VIDEO" and track.muted:
            raise MediaError(f"Video track {track.track_id} cannot use audio mute state.")
        export_tracks.append(
            ExportTrack(
                track_id=track.track_id,
                media_type=media_type,
                role=role,
                index=_track_index(track, project_tracks),
                name=track.name,
                enabled=track.enabled,
                muted=track.muted if media_type == "AUDIO" else False,
                locked=track.locked,
            )
        )

    main_video_tracks = [track for track in project_tracks if track.kind == TrackKind.VIDEO]
    if len(main_video_tracks) != 1:
        raise MediaError("Project must contain exactly one main VIDEO track for EDL V3.")
    original_audio_tracks = [
        track for track in project_tracks if track.kind == TrackKind.AUDIO_SOURCE
    ]

    sequence = ExportSequence(
        fps_num=project.sequence.fps_num,
        fps_den=project.sequence.fps_den,
        width=project.sequence.width,
        height=project.sequence.height,
        audio_sample_rate=project.sequence.audio_sample_rate,
    )
    export_clips: list[ExportVideoClip | ExportAudioClip] = []
    project_clips = {clip.clip_id: clip for clip in project.clips}
    video_adjustments: dict[str, list[int]] = {
        clip.clip_id: [
            clip.source_in_frame or 0,
            clip.source_out_frame or 0,
            clip.timeline_start_frame,
            clip.timeline_end_frame,
        ]
        for clip in project.clips
        if clip.kind == ClipKind.VIDEO
    }
    audio_adjustments: dict[str, list[int]] = {
        clip.clip_id: [
            clip.audio.sample_start,
            clip.audio.sample_end,
            clip.timeline_start_frame,
            clip.timeline_end_frame,
            clip.audio.fade_in_frames,
            clip.audio.fade_out_frames,
        ]
        for clip in project.clips
        if (
            clip.kind == ClipKind.VIDEO
            and clip.audio is not None
            and clip.audio.source_audio_policy == "retain"
        )
    }
    export_transitions: list[ExportTransition] = []

    for transition in project.transitions:
        if transition.kind == ProjectTransitionKind.CUT:
            continue
        left = project_clips.get(transition.from_clip_id)
        right = project_clips.get(transition.to_clip_id)
        if (
            left is None
            or right is None
            or left.kind != ClipKind.VIDEO
            or right.kind != ClipKind.VIDEO
        ):
            raise MediaError(
                f"Transition {transition.transition_id} must connect two video clips."
            )
        if (
            left.track_id != main_video_tracks[0].track_id
            or right.track_id != main_video_tracks[0].track_id
        ):
            raise MediaError(
                f"Transition {transition.transition_id} is supported only on MAIN_VIDEO."
            )
        left_asset = _asset_for_clip(media_by_id, left)
        right_asset = _asset_for_clip(media_by_id, right)
        if (
            left_asset.fps_num is None
            or left_asset.fps_den is None
            or right_asset.fps_num is None
            or right_asset.fps_den is None
            or left.source_out_frame is None
            or right.source_in_frame is None
            or left_asset.duration_frames is None
            or right_asset.duration_frames is None
        ):
            raise MediaError(
                f"Transition {transition.transition_id} is missing source FPS or duration."
            )

        outgoing_record_frames = (transition.duration_frames + 1) // 2
        incoming_record_frames = transition.duration_frames - outgoing_record_frames
        outgoing_source_frames = _sequence_frames_to_source_frames(
            outgoing_record_frames,
            source_fps_num=left_asset.fps_num,
            source_fps_den=left_asset.fps_den,
            sequence_fps_num=project.sequence.fps_num,
            sequence_fps_den=project.sequence.fps_den,
        )
        incoming_source_frames = _sequence_frames_to_source_frames(
            incoming_record_frames,
            source_fps_num=right_asset.fps_num,
            source_fps_den=right_asset.fps_den,
            sequence_fps_num=project.sequence.fps_num,
            sequence_fps_den=project.sequence.fps_den,
        )
        if transition.outgoing_handle_frames < outgoing_source_frames:
            raise MediaError(
                f"Transition {transition.transition_id} has insufficient outgoing "
                "source handles for the sequence timebase."
            )
        if transition.incoming_handle_frames < incoming_source_frames:
            raise MediaError(
                f"Transition {transition.transition_id} has insufficient incoming "
                "source handles for the sequence timebase."
            )
        left_values = video_adjustments[left.clip_id]
        right_values = video_adjustments[right.clip_id]
        left_values[1] += outgoing_source_frames
        left_values[3] += outgoing_record_frames
        right_values[0] -= incoming_source_frames
        right_values[2] -= incoming_record_frames
        left_audio_values = audio_adjustments.get(left.clip_id)
        if left_audio_values is not None and left.audio is not None:
            outgoing_samples = _sequence_frames_to_samples(
                outgoing_record_frames,
                sample_rate=left.audio.sample_rate,
                sequence_fps_num=project.sequence.fps_num,
                sequence_fps_den=project.sequence.fps_den,
            )
            left_audio_values[1] += outgoing_samples
            left_audio_values[3] += outgoing_record_frames
            left_audio_values[5] = max(left_audio_values[5], outgoing_record_frames)
        right_audio_values = audio_adjustments.get(right.clip_id)
        if right_audio_values is not None and right.audio is not None:
            incoming_samples = _sequence_frames_to_samples(
                incoming_record_frames,
                sample_rate=right.audio.sample_rate,
                sequence_fps_num=project.sequence.fps_num,
                sequence_fps_den=project.sequence.fps_den,
            )
            right_audio_values[0] -= incoming_samples
            right_audio_values[2] -= incoming_record_frames
            right_audio_values[4] = max(right_audio_values[4], incoming_record_frames)
        if (
            left_values[1] > left_asset.duration_frames
            or right_values[0] < 0
            or right_values[2] < 0
            or (left_audio_values is not None and left_audio_values[0] < 0)
            or (right_audio_values is not None and right_audio_values[0] < 0)
        ):
            raise MediaError(
                f"Transition {transition.transition_id} exceeds available source handles."
            )
        effect = _TRANSITION_MAPPING.get(transition.kind)
        if effect is None:
            raise MediaError(
                f"Transition {transition.transition_id} has unsupported effect "
                f"{transition.kind.value}."
            )
        export_transitions.append(
            ExportTransition(
                transition_id=transition.transition_id,
                from_clip_id=transition.from_clip_id,
                to_clip_id=transition.to_clip_id,
                kind=effect,
                duration_frames=transition.duration_frames,
            )
        )

    for clip in project.clips:
        asset = _asset_for_clip(media_by_id, clip)
        if clip.kind == ClipKind.AUDIO:
            if clip.audio is None:
                raise MediaError(
                    f"Legacy frame-based audio clip {clip.clip_id} requires sample-based "
                    "migration before EDL V3 export."
                )
            if asset.media_type != "audio":
                raise MediaError(f"Audio clip {clip.clip_id} must reference audio media.")
            placement = clip.audio
            if placement is None:
                raise MediaError(f"Audio clip {clip.clip_id} has no sample-based source range.")
            if placement.source_audio_policy == "replace":
                raise MediaError(
                    f"Audio clip {clip.clip_id} cannot use the replace source-audio policy."
                )
            audio_track = next(
                (track for track in project_tracks if track.track_id == clip.track_id),
                None,
            )
            if audio_track is None:
                raise MediaError(f"Audio clip {clip.clip_id} references an unknown track.")
            if audio_track.kind not in {
                TrackKind.AUDIO_SOURCE,
                TrackKind.AUDIO_DIALOGUE,
                TrackKind.AUDIO_MUSIC,
                TrackKind.AUDIO_SFX,
            }:
                raise MediaError(f"Audio clip {clip.clip_id} is not on an audio track.")
            stream: AudioStream | None
            if placement.stream_id is None:
                if len(asset.audio_streams) != 1:
                    raise MediaError(
                        f"Audio clip {clip.clip_id} must identify its source stream explicitly."
                    )
                stream = asset.audio_streams[0]
            else:
                stream = next(
                    (
                        item for item in asset.audio_streams
                        if item.stream_id == placement.stream_id
                    ),
                    None,
                )
            if stream is None:
                raise MediaError(
                    f"Audio stream {placement.stream_id} is missing "
                    f"from media {asset.media_id}."
                )
            if stream.sample_rate != placement.sample_rate:
                raise MediaError(
                    f"Audio sample rate mismatch for stream {stream.stream_id}."
                )
            source_duration = audio_durations.get(
                (asset.media_id, stream.stream_id),
                stream.duration_samples,
            )
            if source_duration is None or source_duration <= 0:
                raise MediaError(
                    f"Full audio duration is required for stream {stream.stream_id} "
                    f"on {asset.media_id}."
                )
            if placement.sample_end > source_duration:
                raise MediaError(
                    f"Audio clip {clip.clip_id} source range exceeds stream duration."
                )
            _, audio_role = _TRACK_MAPPING[audio_track.kind]
            export_clips.append(
                ExportAudioClip(
                    clip_id=clip.clip_id,
                    track_id=clip.track_id,
                    media_id=asset.media_id,
                    source_stream_id=stream.stream_id,
                    audio_role=cast(AudioRole, audio_role),
                    source_in_samples=placement.sample_start,
                    source_out_samples=placement.sample_end,
                    source_duration_samples=source_duration,
                    source_sample_rate=placement.sample_rate,
                    record_in_frames=clip.timeline_start_frame,
                    record_out_frames=clip.timeline_end_frame,
                    gain_db=placement.gain_db,
                    pan=placement.pan,
                    muted=not clip.enabled or placement.source_audio_policy == "mute",
                    fade_in_frames=placement.fade_in_frames,
                    fade_out_frames=placement.fade_out_frames,
                )
            )
            continue
        if clip.kind != ClipKind.VIDEO:
            raise MediaError(
                f"Clip kind {clip.kind.value} is not yet supported by the EDL V3 adapter."
            )
        if asset.media_type != "video":
            raise MediaError(f"Video clip {clip.clip_id} must reference video media.")
        if (
            asset.duration_frames is None
            or asset.fps_num is None
            or asset.fps_den is None
            or clip.source_in_frame is None
            or clip.source_out_frame is None
            or clip.source_fps_num is None
            or clip.source_fps_den is None
        ):
            raise MediaError(f"Video clip {clip.clip_id} is missing source timing metadata.")
        if (
            clip.source_fps_num != asset.fps_num
            or clip.source_fps_den != asset.fps_den
        ):
            raise MediaError(f"Video clip {clip.clip_id} FPS differs from media metadata.")
        if clip.playback_rate.numerator != clip.playback_rate.denominator:
            raise MediaError(f"Retimed clip {clip.clip_id} is not yet supported.")
        if clip.effects:
            raise MediaError(f"Clip {clip.clip_id} has effects not yet supported by EDL V3.")

        source_in, source_out, record_in, record_out = video_adjustments[clip.clip_id]
        video = ExportVideoClip(
            clip_id=clip.clip_id,
            track_id=clip.track_id,
            media_id=clip.media_id or "",
            source_in_frames=source_in,
            source_out_frames=source_out,
            source_duration_frames=asset.duration_frames,
            source_fps_num=asset.fps_num,
            source_fps_den=asset.fps_den,
            record_in_frames=record_in,
            record_out_frames=record_out,
            enabled=clip.enabled,
            opacity=_validate_transform(clip),
            color_look=_color_look(clip),
        )
        export_clips.append(video)

        original_placement = clip.audio
        if (
            original_placement is None
            or original_placement.source_audio_policy in {"mute", "replace"}
        ):
            continue
        if original_placement.source_audio_policy == "detached":
            raise MediaError(
                f"Detached original audio for clip {clip.clip_id} requires explicit "
                "standalone audio clip creation."
            )
        if len(original_audio_tracks) != 1:
            raise MediaError(
                "Original audio placement requires exactly one AUDIO_SOURCE track."
            )
        if original_placement.stream_id is None:
            if len(asset.audio_streams) != 1:
                raise MediaError(
                    f"Clip {clip.clip_id} must identify its source audio stream explicitly."
                )
            stream_id = asset.audio_streams[0].stream_id
        else:
            stream_id = original_placement.stream_id
        original_stream = next(
            (item for item in asset.audio_streams if item.stream_id == stream_id),
            None,
        )
        if original_stream is None:
            raise MediaError(f"Audio stream {stream_id} is missing from media {asset.media_id}.")
        if original_stream.sample_rate != original_placement.sample_rate:
            raise MediaError(f"Audio sample rate mismatch for stream {stream_id}.")
        source_duration = audio_durations.get(
            (asset.media_id, stream_id),
            original_stream.duration_samples,
        )
        if source_duration is None or source_duration <= 0:
            raise MediaError(
                f"Full audio duration is required for stream {stream_id} on {asset.media_id}."
            )
        adjusted_audio = audio_adjustments.get(clip.clip_id)
        if adjusted_audio is None:
            audio_source_in = original_placement.sample_start
            audio_source_out = original_placement.sample_end
            audio_record_in = clip.timeline_start_frame
            audio_record_out = clip.timeline_end_frame
            audio_fade_in = original_placement.fade_in_frames
            audio_fade_out = original_placement.fade_out_frames
        else:
            (
                audio_source_in,
                audio_source_out,
                audio_record_in,
                audio_record_out,
                audio_fade_in,
                audio_fade_out,
            ) = adjusted_audio
        if audio_source_in < 0 or audio_source_out > source_duration:
            raise MediaError(
                f"Clip {clip.clip_id} original audio transition handles exceed stream duration."
            )
        audio_track = original_audio_tracks[0]
        export_clips.append(
            ExportAudioClip(
                clip_id=f"{clip.clip_id}:original-audio",
                track_id=audio_track.track_id,
                media_id=asset.media_id,
                source_stream_id=original_stream.stream_id,
                audio_role="ORIGINAL_AUDIO",
                source_in_samples=audio_source_in,
                source_out_samples=audio_source_out,
                source_duration_samples=source_duration,
                source_sample_rate=original_placement.sample_rate,
                record_in_frames=audio_record_in,
                record_out_frames=audio_record_out,
                gain_db=original_placement.gain_db,
                pan=original_placement.pan,
                muted=not clip.enabled or original_placement.source_audio_policy == "mute",
                fade_in_frames=audio_fade_in,
                fade_out_frames=audio_fade_out,
                linked_clip_id=clip.clip_id,
            )
        )

    try:
        return ExportTimeline(
            sequence=sequence,
            tracks=tuple(export_tracks),
            clips=tuple(export_clips),
            transitions=tuple(export_transitions),
        )
    except ValidationError as exc:
        raise MediaError(
            "Project timeline failed EDL V3 validation.",
            hint=str(exc),
        ) from exc


__all__ = ["project_to_edl_v3"]






