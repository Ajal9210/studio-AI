# Studio AI Product Experience Contract

Status: Approved product direction
Applies to: Studio AI Premiere Pro panel, Desktop Agent, Studio Cloud and website account
Branch: beta/windows-desktop-distribution

## 1. Product definition

Studio AI is a full AI assistant that works inside Adobe Premiere Pro. It is not a standalone video editor and the Premiere panel is not an activity-reporting dashboard. The user's editing work and creative assistance happen in Premiere Pro; usage history, diagnostics summaries and account records are presented outside the panel.

The product has three deliberately separated user experiences:

1. Premiere Pro panel: the complete creative assistant and primary editing interaction.
2. Desktop Agent: a small background integration and synchronization helper with limited status information.
3. Studio AI website personal account: the authoritative, complete account, activity, usage and financial reporting destination.

## 2. Premiere Pro assistant: full creative workspace

The panel must behave as a capable, conversational, context-aware assistant, not as a collection of unrelated dashboard tiles.

### Core interaction
- Natural-language command and conversation interface.
- Understand the user's intent, ask only for missing task-critical details, and explain the proposed action before consequential changes.
- Understand the active Premiere project and sequence through a safe, explicit Bridge contract.
- Show task progress, actionable errors, results and recovery choices within the current creative workflow.
- Preserve user control: never silently replace, overwrite, delete or materially alter an open project or sequence. Require clear confirmation for consequential imports or changes.

### Creative capabilities
The assistant's capability roadmap includes:
- Project and media understanding, including scene, shot and audio analysis.
- Story structure, highlights, pacing and edit-plan recommendations.
- Automatic montage and timeline assembly.
- Multi-track editing and clip placement.
- Music selection/placement, beat-aware editing and audio cleanup/mixing.
- Speech recognition, subtitle creation, timing, styling and timeline delivery.
- Transitions, effects, motion and color assistance.
- Quality inspection, issue explanation and corrective suggestions.
- Export preparation and render workflow assistance where supported by the Premiere integration.

Capabilities must be connected to real engines and report truthful availability. A visual control must not imply a capability is implemented when it is only planned. Unsupported requests must receive a clear explanation and a safe alternative.

### Panel must not contain
- Full activity history or monthly usage reports.
- Payment history, invoices, receipts or subscription accounting.
- Desktop diagnostics dashboards, device administration or update management.
- A duplicate of the website personal account.

A short in-context task result is allowed because it is part of the active creative interaction. It must not become a separate historical reporting centre.

## 3. Desktop Agent: small background helper

Desktop is not a second editor and must not compete with Premiere as the creative workspace.

Responsibilities:
- Start, monitor and maintain the authenticated local Premiere Bridge.
- Discover supported Premiere installations and report connection readiness.
- Authenticate the user and maintain a secure Cloud session/device binding.
- Synchronize privacy-safe activity and usage metadata to Studio Cloud.
- Show concise local status: Premiere/Bridge connection, Cloud connection, last sync, agent version and actionable connection errors.
- Provide limited recent activity/status information and a link to the website account for full reports.
- Support diagnostics and safe update notifications when those workflows are implemented.

Desktop must not require users to find, create or manually upload diagnostic JSON files during normal operation. Diagnostics collection and safe submission should be guided/automated with explicit consent where required.

Desktop must not become the primary place for editing, AI commands, full activity history, payment details or monthly reports.

## 4. Website personal account: complete reporting centre

The personal account is the authoritative user-facing destination for full information.

### Activity history
For each task, show timestamp, task type, status, duration, safe summary, result and originating device/app. Provide filters and pagination.

### AI service usage
Show which modules/capabilities were used, counts, duration and usage units where applicable. Separate measured usage from estimated usage and clearly label estimates.

### Financial records
Show plan/subscription, confirmed payments, amount and currency, transaction date, provider/reference, payment status, refunds and receipt/invoice where available. Only verified payment-provider events or trusted staff-confirmed transactions count as actual payments. Never present AI usage estimates as money paid. Free-plan usage is not a payment.

### Monthly reports
Provide monthly task totals, module usage, time, success/failure summaries, actual payments and comparisons with previous periods.

### Devices and integration
Show registered devices, app/agent versions, last activity, Bridge/Cloud connection state and relevant license/device events.

## 5. Shared event and privacy contract

Premiere Panel and Desktop Agent may produce structured events for Cloud reporting. Events must be scoped to the authenticated account and device and correlated across panel, agent and Cloud.

Allowed metadata should be allowlisted and minimal: event/capability identifiers, timestamps, duration, status, safe summaries, app/module versions, device ID and correlation IDs.

Never upload:
- Original photos, videos or audio.
- Premiere project files, project contents, thumbnails or media bytes.
- Local file paths, source filenames or folder names.
- Raw credentials, Bridge tokens, session cookies or private keys.
- Raw prompts, transcripts or other personal creative content by default.

Sanitize Premiere snapshots before any reporting or Cloud sync. Local paths and media identifiers must not leak through logs, event payloads or error reports. Use synthetic data in automated tests.

## 6. System topology

Adobe Premiere Pro + Studio AI Panel
    <-> authenticated loopback Premiere Bridge
    <-> Studio AI Desktop Agent
    <-> Studio Cloud API and database
    <-> Studio AI website personal account

The panel is the creative assistant. The Desktop Agent is the local integration/sync helper. Cloud is the metadata and account system of record. The website account presents complete user reports.

## 7. UX and implementation acceptance criteria

- The Premiere panel opens as a usable assistant conversation/workspace and is focused on the user's current creative task.
- The panel can receive a natural-language request, validate context, invoke supported capabilities and present progress/results/errors.
- Panel controls map to real implemented operations; planned capabilities are visibly marked unavailable or not yet supported.
- Consequential Premiere changes require explicit confirmation and safe recovery behavior.
- Desktop starts/maintains Bridge and Cloud connectivity without asking ordinary users to handle technical tokens or diagnostic JSON.
- Desktop shows only concise operational status and a clear route to the personal account.
- The website account provides complete activity, usage, payment, monthly and device reporting.
- Actual payments and estimated usage are stored and displayed as separate concepts.
- Privacy tests prove that media bytes, project files, local paths, filenames and credentials are excluded from Cloud events.
- No UI or documentation claims end-to-end Premiere functionality until it passes a practical Premiere test.

## 8. Delivery order

1. Stabilize Bridge discovery, token lifecycle and panel-agent pairing.
2. Define and test the safe Premiere context/action contract.
3. Build the Premiere assistant interaction shell and connect existing verified capabilities.
4. Implement the metadata-only activity/usage event contract and Desktop Agent sync.
5. Add complete personal-account activity, usage, payment and monthly reporting.
6. Expand creative capabilities and validate each one inside a supported Premiere installation.

This contract supersedes any conflicting proposal that makes Desktop the main editor or places full reporting inside the Premiere panel. It does not authorize deployment, public release or production payment activation.
