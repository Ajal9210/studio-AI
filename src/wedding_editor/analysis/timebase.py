"""Exact rational frame/timebase helpers for scene analysis."""

from __future__ import annotations

from fractions import Fraction


def normalize_rational(
    value: str | int | Fraction, denominator: int | None = None
) -> tuple[int, int]:
    """Return a reduced positive rational pair."""
    try:
        fraction = (
            Fraction(int(value), denominator)
            if denominator is not None
            else (
                value
                if isinstance(value, Fraction)
                else Fraction(value.strip() if isinstance(value, str) else value)
            )
        )
    except (ValueError, ZeroDivisionError) as exc:
        raise ValueError(f"Invalid rational value: {value!r}") from exc
    if fraction <= 0:
        raise ValueError("Rational value must be positive.")
    return fraction.numerator, fraction.denominator


def fps_fraction(fps_num: int, fps_den: int) -> Fraction:
    if fps_num <= 0 or fps_den <= 0:
        raise ValueError("FPS numerator and denominator must be positive.")
    return Fraction(fps_num, fps_den)


def seconds_to_frame(seconds: int | float | str | Fraction, fps_num: int, fps_den: int = 1) -> int:
    if fps_num <= 0 or fps_den <= 0:
        raise ValueError("FPS numerator and denominator must be positive.")
    value = Fraction(str(seconds)) if isinstance(seconds, float) else Fraction(seconds)
    if value < 0:
        raise ValueError("Seconds cannot be negative.")
    frames = value * fps_num / fps_den
    return (2 * frames.numerator + frames.denominator) // (2 * frames.denominator)


def frame_to_seconds(frame: int, fps_num: int, fps_den: int = 1) -> Fraction:
    if frame < 0 or fps_num <= 0 or fps_den <= 0:
        raise ValueError("Frame must be non-negative and FPS must be positive.")
    return Fraction(frame * fps_den, fps_num)


def duration_frames_from(
    *,
    fps_num: int,
    fps_den: int,
    duration_seconds: int | float | str | None = None,
    nb_frames: int | str | None = None,
    time_base: str | None = None,
    duration_ts: int | str | None = None,
) -> int:
    """Prefer nb_frames, then duration/time_base, then duration*FPS."""
    if fps_num <= 0 or fps_den <= 0:
        raise ValueError("FPS numerator and denominator must be positive.")
    if nb_frames not in (None, "", "N/A"):
        count = int(nb_frames)
        if count < 0:
            raise ValueError("nb_frames cannot be negative.")
        return count
    if time_base and duration_ts not in (None, "", "N/A"):
        base = Fraction(time_base)
        ticks = int(duration_ts)
        if base <= 0 or ticks < 0:
            raise ValueError("time_base must be positive and duration_ts non-negative.")
        exact_frames = Fraction(ticks) * base * fps_num / fps_den
        return (2 * exact_frames.numerator + exact_frames.denominator) // (
            2 * exact_frames.denominator
        )
    if duration_seconds is None:
        raise ValueError("A duration or nb_frames value is required.")
    duration = (
        Fraction(str(duration_seconds))
        if isinstance(duration_seconds, float)
        else Fraction(duration_seconds)
    )
    if duration < 0:
        raise ValueError("Duration cannot be negative.")
    return seconds_to_frame(duration, fps_num, fps_den)
