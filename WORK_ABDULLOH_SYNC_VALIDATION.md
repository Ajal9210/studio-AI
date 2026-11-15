# Abdulloh Workstream: Multicam Sync Validation

Branch: `work/abdulloh-sync-validation`

## Assignment
Create deterministic, synthetic-only test material and independently validate the existing Multicam Sync algorithm against:
- a known positive offset;
- reduced gain and additive noise;
- controlled clock drift;
- source-waveform immutability and repeatability.

## Current environment constraint
This PC has Python 3.12 but does not have NumPy or pytest installed. Do not install packages or alter system configuration. Use Python standard library only to generate fixtures. Main PC will run the algorithm-level pytest suite when the fixtures are reviewed.

## Fixture generator
Run:
```powershell
python tools/sync_validation/generate_fixtures.py
```
The generator refuses to overwrite an existing output directory. It creates only synthetic WAV files and a SHA-256 manifest under the requested output path. Do not point it at any camera-card, footage, project, or source-media directory.

## Deliverables
1. Synthetic fixture generator and manifest.
2. A short validation note recording expected offset/drift, hashes, Python version, and any observed limitations.
3. A bug report with reproducible synthetic parameters if algorithm accuracy falls outside the agreed tolerance.

## Boundaries
- Do not edit `src/wedding_editor/analysis/multicam_sync.py`, `sync_runner.py`, or Premiere Bridge files.
- Do not render video or open Premiere/Media Encoder.
- Do not touch original media or user project files.
- Commit only this branch and push only after review. Never force-push.
