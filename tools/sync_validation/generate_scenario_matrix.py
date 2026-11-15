"""Generate a matrix of isolated synthetic sync fixtures; never reads real media."""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

import generate_fixtures as base


CASES = (
    {
        "name": "baseline_gain_noise_drift",
        "duration": 24,
        "offset": 0.48,
        "clock_drift_ppm": 1500.0,
        "gain": 0.42,
        "noise": 0.012,
    },
    {
        "name": "low_gain_high_noise",
        "duration": 24,
        "offset": 0.35,
        "clock_drift_ppm": 800.0,
        "gain": 0.20,
        "noise": 0.040,
    },
    {
        "name": "long_recording_drift",
        "duration": 60,
        "offset": 0.62,
        "clock_drift_ppm": 2200.0,
        "gain": 0.55,
        "noise": 0.018,
    },
)


def create_case(root: Path, case: dict[str, object], seed: int) -> None:
    base.SAMPLE_RATE = 16_000
    base.DURATION_SECONDS = int(case["duration"])
    base.OFFSET_SECONDS = float(case["offset"])
    base.CANDIDATE_CLOCK_DRIFT_PPM = float(case["clock_drift_ppm"])
    base.EXPECTED_RELATIVE_DRIFT_PPM = -base.CANDIDATE_CLOCK_DRIFT_PPM

    count = base.SAMPLE_RATE * base.DURATION_SECONDS
    reference = [base.reference_sample(i) for i in range(count)]
    delay = round(base.OFFSET_SECONDS * base.SAMPLE_RATE)
    rate_scale = 1.0 + base.CANDIDATE_CLOCK_DRIFT_PPM / 1_000_000.0
    rng = random.Random(seed)
    gain, noise = float(case["gain"]), float(case["noise"])
    candidate = [0.0] * delay
    for i in range(count - delay):
        source_index = min(count - 1, max(0, round(i * rate_scale)))
        candidate.append(gain * reference[source_index] + rng.uniform(-noise, noise))

    hash_a = base.write_wav(root / "CAM_A_reference.wav", reference)
    hash_b = base.write_wav(root / "CAM_B_gain_noise_drift.wav", candidate)
    manifest = {
        "schema": "studio-ai-synthetic-sync-fixtures/1",
        "case": case["name"],
        "sample_rate": base.SAMPLE_RATE,
        "duration_seconds": base.DURATION_SECONDS,
        "expected_candidate_offset_seconds": base.OFFSET_SECONDS,
        "expected_candidate_drift_ppm": base.EXPECTED_RELATIVE_DRIFT_PPM,
        "candidate_clock_drift_ppm": base.CANDIDATE_CLOCK_DRIFT_PPM,
        "candidate_gain": gain,
        "candidate_noise_amplitude": noise,
        "source_policy": "synthetic_only",
        "files": {
            "CAM_A_reference.wav": {"sha256": hash_a},
            "CAM_B_gain_noise_drift.wav": {"sha256": hash_b},
        },
    }
    (root / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(
        f"CREATED {case['name']}: {base.DURATION_SECONDS}s, "
        f"offset={base.OFFSET_SECONDS}s, gain={gain}, noise={noise}, "
        f"drift={base.EXPECTED_RELATIVE_DRIFT_PPM}ppm"
    )


def main() -> int:
    output = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path("sync_scenario_matrix").resolve()
    if output.exists():
        print(f"Refusing to overwrite existing path: {output}", file=sys.stderr)
        return 2
    output.mkdir(parents=True)
    for index, case in enumerate(CASES):
        case_dir = output / str(case["name"])
        case_dir.mkdir()
        create_case(case_dir, case, 20261115 + index)
    print("Synthetic-only matrix created. No production media was accessed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
