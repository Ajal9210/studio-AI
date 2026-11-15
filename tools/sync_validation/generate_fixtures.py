"""Generate isolated synthetic multicamera WAV fixtures using only Python stdlib.

The output directory must not already exist. No real media is read or modified.
Run: python tools/sync_validation/generate_fixtures.py [output-directory]
"""
from __future__ import annotations

import hashlib
import json
import math
import random
import struct
import sys
import wave
from pathlib import Path

SAMPLE_RATE = 16_000
DURATION_SECONDS = 24
OFFSET_SECONDS = 0.48
# The candidate clock runs 1500 ppm faster, so measured candidate offset
# decreases by approximately 1500 microseconds per second of reference time.
CANDIDATE_CLOCK_DRIFT_PPM = 1_500.0
EXPECTED_RELATIVE_DRIFT_PPM = -CANDIDATE_CLOCK_DRIFT_PPM


def reference_sample(index: int) -> float:
    t = index / SAMPLE_RATE
    gate = 0.18 if int(t * 7.0) % 7 in (0, 1, 3, 4) else 0.015
    carrier = (
        0.48 * math.sin(2 * math.pi * (173 + 1.7 * t) * t)
        + 0.27 * math.sin(2 * math.pi * 311 * t)
        + 0.16 * math.sin(2 * math.pi * 487 * t)
    )
    pulse = 0.55 + 0.45 * math.sin(2 * math.pi * 2.3 * t) ** 2
    return max(-0.95, min(0.95, gate * pulse * carrier))


def write_wav(path: Path, samples: list[float]) -> str:
    pcm = bytearray()
    for value in samples:
        pcm.extend(struct.pack("<h", int(max(-1.0, min(1.0, value)) * 32767)))
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(SAMPLE_RATE)
        handle.writeframes(pcm)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    output = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("synthetic_multicam_fixtures")
    output = output.resolve()
    if output.exists():
        print(f"Refusing to overwrite existing path: {output}", file=sys.stderr)
        return 2
    output.mkdir(parents=True)
    rng = random.Random(20261115)
    count = SAMPLE_RATE * DURATION_SECONDS
    reference = [reference_sample(i) for i in range(count)]
    delay = round(OFFSET_SECONDS * SAMPLE_RATE)
    candidate: list[float] = [0.0] * delay
    rate_scale = 1.0 + CANDIDATE_CLOCK_DRIFT_PPM / 1_000_000.0
    for i in range(count - delay):
        source_index = min(count - 1, max(0, round(i * rate_scale)))
        candidate.append(0.42 * reference[source_index] + rng.uniform(-0.012, 0.012))
    reference_hash = write_wav(output / "CAM_A_reference.wav", reference)
    candidate_hash = write_wav(output / "CAM_B_gain_noise_drift.wav", candidate)
    manifest = {
        "schema": "studio-ai-synthetic-sync-fixtures/1",
        "sample_rate": SAMPLE_RATE,
        "duration_seconds": DURATION_SECONDS,
        "expected_candidate_offset_seconds": OFFSET_SECONDS,
        "expected_candidate_drift_ppm": EXPECTED_RELATIVE_DRIFT_PPM,
        "candidate_clock_drift_ppm": CANDIDATE_CLOCK_DRIFT_PPM,
        "candidate_gain": 0.42,
        "candidate_noise_amplitude": 0.012,
        "source_policy": "synthetic_only",
        "files": {
            "CAM_A_reference.wav": {"sha256": reference_hash},
            "CAM_B_gain_noise_drift.wav": {"sha256": candidate_hash},
        },
    }
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Created synthetic fixtures only: {output}")
    print(f"Expected initial offset: {OFFSET_SECONDS}s; relative drift: {EXPECTED_RELATIVE_DRIFT_PPM}ppm")
    print("No source media was read or changed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
