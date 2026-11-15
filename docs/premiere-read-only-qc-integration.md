# Premiere read-only QC Bridge integration

Status: implemented as a synthetic-tested prototype; real Premiere compatibility is not verified.

## Flow

1. Bridge preflight validates the package and creates a non-authorizing receipt.
2. A user explicitly confirms import. Bridge queues a command tied to that receipt.
3. CEP displays the import and waits for a separate user click.
4. CEP posts the host import result to `/result/{command_id}`.
5. Only after that exact command has a stored `ok: true` result may CEP call `inspectActiveSequence()` through a separate Read-only QC button.
6. CEP posts the returned snapshot to `POST /qc/{command_id}`.
7. Bridge resolves the command, completed result, receipt and XML SHA-256 internally, then creates the bound snapshot envelope. The client cannot choose or override those binding values.
8. `GET /qc/{command_id}` returns the stored envelope.

## Safety gates

- QC is unavailable before a successful import result.
- Failed or cancelled imports cannot submit QC.
- Only a read-only snapshot with project/source mutation flags false is accepted.
- Duplicate QC submissions for one command are rejected.
- Snapshot schema, track indexes, clip counts and timing values are validated.
- Missing optional metadata produces `review_required`, not a PASS.
- QC does not save, modify, relink, repair, import, close, or move anything.
- The CEP QC action is user-triggered. It is not automatically run after import, because Premiere may not yet have activated the intended sequence.
- The Bridge keeps QC records separately from import results.

## Endpoint shape

- `POST /qc/{command_id}`: body `{"snapshot": <Premiere sequence snapshot>}`; accepted only after successful import.
- `GET /qc/{command_id}`: returns the server-bound snapshot envelope.
- The Bridge supplies `command_id`, `receipt_id`, and `handoff_xml_sha256` from its own confirmed records.

## Limitations

The Bridge process stores results and QC envelopes in memory. Restart recovery/persistent QC history is not implemented. CEP currently retains the successful command only in the current panel session, so a panel reconnect does not yet restore the QC button. Large active sequences may exceed the existing 64 KiB request limit and will be rejected safely.

No actual Premiere process, CEP installation, user project, or original media was used. Tests use mock host objects and temporary synthetic fixtures only.


## Timeline comparison implementation update

The Bridge now reads the exact XML path already bound to the completed import, confirms it remains inside OUTPUT, enforces the XML size limit, and recomputes SHA-256 before comparing it with the preflight receipt. It then produces a separate `post_import_qc` receipt using `premiere_qc_compare.py`. The comparator checks sequence FPS, video/audio track counts, per-track clip counts, media path identity, clip durations and clip start offsets. It does not open source media and does not call any Premiere mutation API.

The CEP panel remains user-triggered. After the user clicks Read-only QC, it displays the separate QC summary and each of the seven check statuses. `snapshot_valid` remains a structural/binding status only; `post_import_qc.status` is the comparison result. Missing data produces REVIEW, confirmed mismatches produce FAIL. Synthetic comparator tests are not evidence of real Premiere compatibility.

A separate `docs/REAL_TEST_REGISTER.md` records all real-environment tests that remain blocked pending explicit user approval.
