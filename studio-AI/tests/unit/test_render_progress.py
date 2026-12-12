from __future__ import annotations

import threading

import pytest

from wedding_editor.render.progress import (
    RenderCancellationToken,
    RenderCancelledError,
    RenderJobLifecycle,
    RenderJobState,
    parse_ffmpeg_progress,
)


def test_lifecycle_follows_valid_render_path_and_only_completes_after_verification():
    lifecycle = RenderJobLifecycle()
    assert lifecycle.state is RenderJobState.QUEUED
    assert not lifecycle.is_terminal

    for state in (
        RenderJobState.PREFLIGHT,
        RenderJobState.RENDERING,
        RenderJobState.VERIFYING,
    ):
        assert lifecycle.transition(state) is state
    assert not lifecycle.is_terminal
    assert lifecycle.transition(RenderJobState.COMPLETED) is RenderJobState.COMPLETED
    assert lifecycle.is_terminal


@pytest.mark.parametrize(
    ("start", "target"),
    [
        (RenderJobState.QUEUED, RenderJobState.RENDERING),
        (RenderJobState.QUEUED, RenderJobState.VERIFYING),
        (RenderJobState.PREFLIGHT, RenderJobState.COMPLETED),
        (RenderJobState.RENDERING, RenderJobState.COMPLETED),
        (RenderJobState.COMPLETED, RenderJobState.FAILED),
        (RenderJobState.FAILED, RenderJobState.RENDERING),
        (RenderJobState.CANCELLED, RenderJobState.PREFLIGHT),
    ],
)
def test_lifecycle_rejects_invalid_transitions(start, target):
    lifecycle = RenderJobLifecycle()
    if start is not RenderJobState.QUEUED:
        lifecycle.transition(RenderJobState.PREFLIGHT)
    if start in (RenderJobState.RENDERING, RenderJobState.COMPLETED):
        lifecycle.transition(RenderJobState.RENDERING)
    if start is RenderJobState.COMPLETED:
        lifecycle.transition(RenderJobState.VERIFYING)
        lifecycle.transition(RenderJobState.COMPLETED)
    elif start is RenderJobState.FAILED:
        lifecycle.transition(RenderJobState.FAILED)
    elif start is RenderJobState.CANCELLED:
        lifecycle.transition(RenderJobState.CANCELLED)

    with pytest.raises(ValueError, match="Invalid render state transition"):
        lifecycle.transition(target)


@pytest.mark.parametrize(
    ("state",),
    [
        (RenderJobState.QUEUED,),
        (RenderJobState.PREFLIGHT,),
        (RenderJobState.RENDERING,),
        (RenderJobState.VERIFYING,),
    ],
)
def test_lifecycle_can_fail_or_cancel_before_terminal_state(state):
    lifecycle = RenderJobLifecycle()
    if state is not RenderJobState.QUEUED:
        lifecycle.transition(RenderJobState.PREFLIGHT)
    if state in (RenderJobState.RENDERING, RenderJobState.VERIFYING):
        lifecycle.transition(RenderJobState.RENDERING)
    if state is RenderJobState.VERIFYING:
        lifecycle.transition(RenderJobState.VERIFYING)
    lifecycle.transition(RenderJobState.CANCELLED)
    assert lifecycle.is_terminal
    assert lifecycle.state is RenderJobState.CANCELLED


def test_lifecycle_rejects_non_enum_target():
    lifecycle = RenderJobLifecycle()
    with pytest.raises(TypeError, match="RenderJobState"):
        lifecycle.transition("rendering")  # type: ignore[arg-type]


def test_cancellation_token_is_cooperative_and_idempotent():
    token = RenderCancellationToken()
    token.raise_if_cancelled()
    token.request_cancel()
    token.request_cancel()
    assert token.is_cancelled
    with pytest.raises(RenderCancelledError, match="cancellation"):
        token.raise_if_cancelled()


def test_cancellation_token_is_visible_across_threads():
    token = RenderCancellationToken()
    thread = threading.Thread(target=token.request_cancel)
    thread.start()
    thread.join()
    assert token.is_cancelled


def test_progress_uses_frame_count_and_parses_common_fields():
    progress = parse_ffmpeg_progress(
        ["frame=250", "fps=25.0", "out_time_us=10000000", "speed=1.5x", "progress=continue"],
        total_frames=1000,
        duration_us=40000000,
    )
    assert progress.frame == 250
    assert progress.fps == 25.0
    assert progress.out_time_us == 10_000_000
    assert progress.speed == 1.5
    assert progress.percent == 25.0
    assert not progress.ended


def test_progress_uses_legacy_out_time_ms_as_microseconds():
    progress = parse_ffmpeg_progress(
        ["out_time_ms=5000000", "progress=continue"],
        duration_us=20_000_000,
    )
    assert progress.out_time_us == 5_000_000
    assert progress.percent == 25.0


def test_progress_parses_clock_time_when_microsecond_fields_are_missing():
    progress = parse_ffmpeg_progress(
        ["out_time=01:02:03.250000", "progress=continue"],
        duration_us=10_000_000_000,
    )
    assert progress.out_time_us == 3_723_250_000
    assert progress.percent == pytest.approx(37.2325)


def test_progress_prefers_frame_ratio_when_both_denominators_exist():
    progress = parse_ffmpeg_progress(
        ["frame=40", "out_time_us=9000000"],
        total_frames=80,
        duration_us=10_000_000,
    )
    assert progress.percent == 50.0


def test_progress_never_reports_100_percent_before_qc_completion():
    progress = parse_ffmpeg_progress(
        ["frame=100", "progress=end"],
        total_frames=100,
    )
    assert progress.ended
    assert progress.percent == 99.9


def test_progress_without_denominator_is_indeterminate():
    progress = parse_ffmpeg_progress(["frame=12", "fps=24"])
    assert progress.frame == 12
    assert progress.percent is None


def test_progress_clamps_negative_and_overrun_percentages():
    negative = parse_ffmpeg_progress(["frame=0"], total_frames=100)
    overrun = parse_ffmpeg_progress(["frame=120"], total_frames=100)
    assert negative.percent == 0.0
    assert overrun.percent == 99.9


@pytest.mark.parametrize("lines", [["frame=-1"], ["fps=NaN"], ["speed=-1x"], ["out_time_us=-1"]])
def test_progress_rejects_invalid_numeric_values(lines):
    with pytest.raises(ValueError):
        parse_ffmpeg_progress(lines, total_frames=10, duration_us=1_000_000)


@pytest.mark.parametrize("lines", [["progress=unknown"], ["out_time=00:61:00"], ["frame=abc"]])
def test_progress_rejects_invalid_protocol_values(lines):
    with pytest.raises(ValueError):
        parse_ffmpeg_progress(lines, total_frames=10, duration_us=1_000_000)


@pytest.mark.parametrize(
    ("kwargs",),
    [
        ({"total_frames": 0},),
        ({"duration_us": 0},),
        ({"total_frames": -1},),
        ({"duration_us": -1},),
    ],
)
def test_progress_rejects_non_positive_denominators(kwargs):
    with pytest.raises(ValueError):
        parse_ffmpeg_progress([], **kwargs)
