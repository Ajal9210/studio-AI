# Studio AI: real-environment test register

Status: Active register. No real-environment test is authorized by this document.
Last reviewed: 2026-11-15

## Operating rule

Development and validation continue with generated fixtures, synthetic timelines, mocked host objects, and temporary SOURCE/OUTPUT directories. A real-environment test may begin only after the user explicitly approves that specific test. Approval for one test does not authorize another.

Never delete, move, rename, overwrite, relink, trim, save, or otherwise modify original media. Never save or modify a user's Premiere project during observational QC. Before and after any separately approved real-media read, verify the source file's SHA-256 where feasible. Do not interrupt an active Premiere or Adobe Media Encoder session.

## Real tests required before production claims

| ID | Area | What must be verified in the real environment | Current state |
|---|---|---|---|
| RT-01 | Premiere API compatibility | Read active sequence metadata, frame dimensions, timebase, track collections, clip timing and media paths across supported Premiere versions | REAL TEST REQUIRED |
| RT-02 | Fractional frame rates | Confirm tick-to-FPS conversion and frame rounding for 23.976, 29.97 DF/NDF, 59.94 and integer rates | REAL TEST REQUIRED |
| RT-03 | CEP lifecycle | Panel connect/reconnect, polling, user-confirmed import, result receipt, QC button visibility and error handling | REAL TEST REQUIRED |
| RT-04 | Actual XML import | Confirm Premiere imports a generated FCP7 XML into a disposable test project and creates the expected sequence/tracks/clips | REAL TEST REQUIRED |
| RT-05 | Timeline parity | Compare imported sequence against the exact handoff XML for track layout, clip count, source in/out, record offsets and durations | REAL TEST REQUIRED |
| RT-06 | Media identity | Verify Premiere's reported media paths map to the exact approved SOURCE files and manifest identities, including Unicode and long paths | REAL TEST REQUIRED |
| RT-07 | Audio behavior | Confirm embedded camera audio, separate audio tracks, channel mapping, sample rates and audio/video alignment | REAL TEST REQUIRED |
| RT-08 | Multicam sync quality | Use approved representative 2–3 camera footage, long recordings, repeated events, gain/noise variation and clock drift; compare sync error against ground truth | REAL TEST REQUIRED |
| RT-09 | Codec and AME stability | Investigate the previously observed MP4 NAL/decode errors against a verified camera-card original and a separately verified copy; confirm AME/FFmpeg behavior without modifying either | REAL TEST REQUIRED |
| RT-10 | Large-project limits | Measure snapshot payload size, CEP/Bridge request limits, long-sequence latency and memory use; define safe pagination/chunking | REAL TEST REQUIRED |
| RT-11 | Recovery and persistence | Restart Bridge and CEP, reconnect, recover the last successful import/QC state without stale command reuse | REAL TEST REQUIRED |
| RT-12 | Performance and stability | Measure ingest, analysis, QC and rendering on the actual supported hardware; confirm no UI freeze or background resource leak | REAL TEST REQUIRED |
| RT-13 | Windows DPAPI | Verify credential encryption/decryption, same-user recovery, other-user rejection and recovery after app restart | REAL TEST REQUIRED |
| RT-14 | Premiere pairing persistence | Verify CEP local storage survives panel/Premiere restarts, auto-connects, forget control works and stale tokens clear | REAL TEST REQUIRED |
| RT-15 | License/billing rotation | Verify signed license token, device binding, renewal period, expiry/revocation and Bridge token rotation through the actual licensing service | REAL TEST REQUIRED |

## Current synthetic coverage

- Snapshot binding is tied to the exact successful Bridge command, confirmed preflight receipt and XML SHA-256.
- A new comparator parses only the approved OUTPUT XML and compares sequence FPS, video/audio track counts, per-track clip counts, media paths, clip durations and clip start offsets.
- Missing or unavailable comparison fields produce `review_required`; observed mismatches produce `fail`; no automatic repair is attempted.
- Comparator tests use synthetic XML and synthetic paths only.
- Bridge HTTP lifecycle tests use temporary synthetic SOURCE and OUTPUT files. They do not launch Premiere, install CEP, open user media or alter a project.

## Exit criteria before any production claim

1. RT-01 through RT-07 pass on a disposable Premiere project with synthetic media.
2. RT-08 and RT-09 pass only on explicitly approved representative media, with before/after source hashes recorded.
3. RT-10 through RT-12 have documented limits and recovery behavior.
4. Any warning, unsupported field or ambiguous identity remains REVIEW, never silently promoted to PASS.
5. The user explicitly approves each real test session and its exact scope.

## Known limitations

- `snapshot_valid` means the snapshot is structurally valid and bound to a completed import. It is not a timeline-parity PASS.
- `post_import_qc.status` is the comparator's separate result. Even a synthetic PASS is not evidence of Premiere compatibility.
- The current comparator uses path equality and seconds-to-frame rounding; Premiere API behavior and fractional-rate edge cases remain unverified.
- The snapshot is currently retained in memory only. Restart recovery is not implemented.

## Added synthetic license-to-Bridge activation coverage

- `licensing.bridge_activation.activate_bridge_from_signed_token` now connects
  the existing Ed25519 verifier to the protected Bridge credential store.
- Synthetic tests generate an ephemeral Ed25519 key and cover active signed
  activation, same-period idempotency, new-period rotation, device mismatch,
  expired-token rejection (including offline-grace renewal attempts), and
  invalid signatures.
- These tests use generated claims and fake credential protection only. They
  do not validate production public-key provisioning, payment callbacks,
  revocation synchronization, Windows DPAPI, or Premiere CEP.
- RT-15 remains **REAL TEST REQUIRED**. Production key configuration, backend
  renewal, entitlement gating in GUI/CLI, expiry/revocation handling, and the
  actual billing lifecycle must be connected before claiming automatic renewal.

## Additional license runtime real-test requirements

- RT-16: Windows DPAPI protection/recovery for the separate signed-license
  token file, atomic replacement, same-user access, other-user rejection, and
  corrupt-file fail-closed behavior.
- RT-17: Publisher release public-key provisioning, key rotation and emergency
  revocation policy. Environment-supplied keys are development-only and must
  not be used for production entitlement.
- RT-18: GUI paste/activation flow and CLI `license activate/status` on a
  provisioned Windows installation; ensure expired, wrong-device, malformed,
  and offline-grace-only tokens cannot start Bridge.
- RT-19: End-to-end renewal with the real licensing/payment backend: new signed
  period, Bridge credential rotation, CEP old-token rejection, one-time entry
  of the new pairing token, and reconnection after Premiere restart.
- None of RT-16 through RT-19 has been run. No real license, billing account,
  Windows DPAPI, Premiere, CEP install, or user project was used.
