"""Independent stdlib-only checks for synthetic Multicam Sync WAV fixtures."""
from __future__ import annotations

import hashlib
import json
import math
import struct
import sys
import wave
from pathlib import Path


def read_mono_pcm(path: Path) -> tuple[int, list[float]]:
    with wave.open(str(path), "rb") as handle:
        if handle.getnchannels() != 1 or handle.getsampwidth() != 2:
            raise ValueError(f"Expected mono 16-bit PCM WAV: {path.name}")
        rate = handle.getframerate()
        raw = handle.readframes(handle.getnframes())
    count = len(raw) // 2
    values = struct.unpack("<" + "h" * count, raw)
    return rate, [sample / 32768.0 for sample in values]


def envelope(samples: list[float], rate: int, bin_seconds: float = 0.01) -> list[float]:
    width = round(rate * bin_seconds)
    result: list[float] = []
    for start in range(0, len(samples) - width + 1, width):
        block = samples[start : start + width]
        result.append(math.sqrt(sum(value * value for value in block) / width))
    return result


def normalized_correlation(left: list[float], right: list[float]) -> float:
    if len(left) != len(right) or not left:
        return -1.0
    mean_left = sum(left) / len(left)
    mean_right = sum(right) / len(right)
    a = [value - mean_left for value in left]
    b = [value - mean_right for value in right]
    denom = math.sqrt(sum(v * v for v in a) * sum(v * v for v in b))
    return sum(x * y for x, y in zip(a, b)) / denom if denom else -1.0


def best_local_lag(
    reference: list[float], candidate: list[float], start: int, width: int,
    expected_lag: int, radius: int,
) -> tuple[int, float]:
    best_lag, best_score = expected_lag, -2.0
    for lag in range(max(0, expected_lag - radius), expected_lag + radius + 1):
        a = reference[start : start + width]
        b = candidate[start + lag : start + lag + width]
        score = normalized_correlation(a, b)
        if score > best_score:
            best_lag, best_score = lag, score
    return best_lag, best_score


def main() -> int:
    root = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else (
        Path.home() / "AppData/Local/Temp/studio-ai-sync-validation-20261115"
    )
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("source_policy") != "synthetic_only":
        raise ValueError("Fixture manifest must declare synthetic_only.")
    decoded: dict[str, tuple[int, list[float]]] = {}
    for name, details in manifest["files"].items():
        path = root / name
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != details["sha256"]:
            raise ValueError(f"SHA-256 mismatch: {name}")
        decoded[name] = read_mono_pcm(path)

    (rate_a, samples_a), (rate_b, samples_b) = (
        decoded["CAM_A_reference.wav"], decoded["CAM_B_gain_noise_drift.wav"]
    )
    if rate_a != rate_b or rate_a != manifest["sample_rate"]:
        raise ValueError("Sample rates differ from manifest.")
    env_a, env_b = envelope(samples_a, rate_a), envelope(samples_b, rate_b)
    bin_seconds = 0.01
    window_bins = 400
    step_bins = 200
    expected_lag = round(manifest["expected_candidate_offset_seconds"] / bin_seconds)
    measured: list[tuple[float, float, float]] = []
    for start in range(0, min(len(env_a), len(env_b)) - window_bins - expected_lag, step_bins):
        lag, score = best_local_lag(env_a, env_b, start, window_bins, expected_lag, 20)
        measured.append((start * bin_seconds + window_bins * bin_seconds / 2, lag * bin_seconds, score))
    if len(measured) < 3:
        raise ValueError("Not enough overlapping validation windows.")
    median_offset = sorted(item[1] for item in measured)[len(measured) // 2]
    xs = [item[0] for item in measured]
    ys = [item[1] for item in measured]
    mean_x, mean_y = sum(xs) / len(xs), sum(ys) / len(ys)
    slope = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys)) / sum(
        (x - mean_x) ** 2 for x in xs
    )
    measured_drift = slope * 1_000_000
    expected_drift = manifest["expected_candidate_drift_ppm"]
    expected_median_offset = (
        manifest["expected_candidate_offset_seconds"] + expected_drift * mean_x / 1_000_000
    )
    min_correlation = min(item[2] for item in measured)
    print(f"Case: {manifest.get('case', 'baseline')}")
    print(f"SHA-256: PASS ({len(decoded)} synthetic files)")
    print(
        f"Median offset: {median_offset:.3f}s "
        f"(drift-adjusted expectation {expected_median_offset:.3f}s)"
    )
    print(f"Measured drift: {measured_drift:.0f}ppm (expected about {expected_drift:.0f}ppm)")
    print(f"Minimum local envelope correlation: {min_correlation:.3f}")
    print("Independent fixture check completed. This is not a production-algorithm pass.")
    if abs(median_offset - expected_median_offset) > 0.03:
        return 1
    if abs(measured_drift - expected_drift) > 900:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
