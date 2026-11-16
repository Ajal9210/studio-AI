# Studio AI Beta v0.0.1 | Windows sinov qo‘llanmasi

## Beta package status

This package is Studio AI Beta v0.0.1, a portable Windows x64 build. It is not an installer. Extract the ZIP to a normal user-writable folder and start `StudioAI.exe`.

## First launch

1. Start `StudioAI.exe`.
2. On the first-run prompt, choose a dedicated output folder, for example `D:\\StudioAI-Output`.
3. Keep original camera cards and source folders separate from the output folder.
4. The application stores its local configuration under `%LOCALAPPDATA%\\StudioAI\\config.yaml`.

The application does not need a cloud account for the local desktop workflow. Do not place original media inside the output folder.

## Suggested controlled test

Use copies of non-sensitive sample media, not the only copy of a client's originals.

1. Launch the application and confirm the project list opens.
2. Create a new project and verify that project metadata is written under the selected output folder.
3. Add a sample media folder and run media indexing.
4. Run scene detection and audio analysis on short sample clips.
5. Review generated analysis outputs and confirm source files were not renamed, moved, overwritten, or deleted.
6. If using Premiere Pro, test XML handoff only on a disposable project and confirm every import manually in Premiere.

## Current implementation boundaries

- Media-quality scores are heuristic, not semantic AI judgements.
- Full automatic AI editing, automatic camera alignment, beat-aware cutting, professional colour grading, and automatic transition rendering are not complete.
- The Premiere bridge currently prepares/queues an XML handoff and requires explicit human confirmation. It does not automate every Premiere operation.
- The CEP panel has not yet been practically validated inside Premiere on a production workstation.
- Cloud accounts, public licensing, payments, and production subscription flows are not part of this local desktop beta.

## Report a beta issue

For each issue, include: Windows version, Studio AI build/commit, exact steps, expected result, actual result, and a screenshot or log with client names and private media paths removed. Never send original media unless a separate, explicit secure transfer process has been approved.
