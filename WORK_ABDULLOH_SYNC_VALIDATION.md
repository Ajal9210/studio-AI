# Abdulloh Workstream: Multicam Sync Validation

Branch: `work/abdulloh-sync-validation`

## Assignment
Generate deterministic synthetic WAVs and independently validate fixture ground truth:
- positive starting offset;
- candidate gain reduction and additive noise;
- controlled clock drift;
- stable SHA-256 and source immutability.

## Environment
Python 3.12 is available, but NumPy and pytest are absent. No packages are installed. The independent fixture checker uses Python standard library only. It checks fixture ground truth, not the production NumPy synchronization algorithm. Main PC runs production-algorithm tests.

## Run
Use a fresh temporary output folder. The generator refuses to overwrite an existing path:
```powershell
python tools\sync_validation\generate_fixtures.py "$env:TEMP\studio-ai-sync-validation-run2"
python tools\sync_validation\validate_fixtures.py "$env:TEMP\studio-ai-sync-validation-run2"
```

## Deliverables
- Synthetic WAV pair and SHA-256 manifest.
- Independent envelope-correlation offset/drift check.
- Reproducible validation note and any algorithm bug report.

## Boundaries
- Do not edit production Multicam Sync or Premiere Bridge code.
- Do not render video or open Premiere/Media Encoder.
- Do not read, copy, move, rename, delete, or modify original media.
- Do not install packages or alter system configuration.
- Commit only this branch. Never force-push.
