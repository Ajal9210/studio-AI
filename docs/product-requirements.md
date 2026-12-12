# Studio AI product requirements and architecture

Product: **Studio AI**
Publisher: **KARIMOV PRODUCTION**

## Product boundary

Studio AI is a full AI assistant that works inside Adobe Premiere Pro. Premiere is
the creative workspace; Studio AI is not a standalone replacement video editor.
The Premiere panel is the primary AI assistant interface, Desktop is a small
background Bridge/Cloud helper, and the website personal account is the complete
activity, usage, payment and monthly reporting centre.

The Premiere panel must focus on conversational creative assistance and real
editing capabilities. It must not become an activity-history, billing or
diagnostics dashboard. Desktop shows concise connection/sync status and limited
recent information, then directs users to the website for complete reports.
Full details and acceptance criteria are defined in
[Studio AI Product Experience Contract](STUDIO_AI_PRODUCT_EXPERIENCE_CONTRACT.md).


Studio AI is a universal AI video-production assistant that prepares and controls
editing workflows with Adobe Premiere Pro. It is not a replacement for Premiere
and is not limited to wedding editing.

The application is local-first. Original photos, videos and audio remain on the
user's computer. Licensing and update services exchange account, entitlement,
device, version and signed-package metadata only.

## 1. AI Editor Core

Responsibilities:
- Project lifecycle and project metadata.
- Media indexing and safe, read-only source access.
- Selected-profile analysis orchestration.
- Scene, shot, audio, camera-sync and quality analysis.
- Automatic edit decisions, EDL generation and delivery validation.
- Progress, logs, recovery and audit reporting.
- Automatic speech recognition and subtitle generation in Uzbek, Russian and English.
- Subtitle timing aligned to detected speech, with editable text and timing.
- SRT export and delivery of captions/subtitles to the Premiere timeline.
- Animated subtitle styles and reusable design templates.

### 1.2. Licensed activity selection

After a user purchases and activates a paid base license, the first application
launch (and every later visit to License / My Features) presents the complete
available activity catalogue. The user independently chooses any three
activities they actually need. The application must not preassign, force, or
silently choose a fixed set of three activities. All eligible catalogue items
are visible before selection, with a plain-language description of each.

The base license provides three simultaneous activity slots. Each separately
purchased add-on license provides three more slots. Up to three add-on licenses
may be attached to one active base subscription, for a maximum of twelve
simultaneously selected activities (three base + nine add-on).

The user may choose any combination from the eligible catalogue, subject only
to the number of slots in their entitlement. The selection screen shows the
number of used and available slots, clearly marks locked items and explains
which add-on is required. Users may replace their selected activities at any
time; changing a selection does not erase projects or outputs created earlier.
The app asks for confirmation before applying a change that disables a feature
currently used by a project. The project records the capability IDs it depends
on and reports clearly if a capability is unavailable under the current license.

The client enforces the signed entitlement for usability, while the server is
authoritative for base and add-on ownership, validity, revocation and account
binding. Add-on licenses are separately purchasable entitlements linked to the
same account and active base subscription; they are not standalone subscriptions.
When the base subscription expires or is revoked, add-ons cannot independently
authorize new activity until the base subscription is valid again. Existing
projects and outputs remain accessible.

Each independently selectable activity has a stable capability ID and a clear
scope. Subtitles are part of this catalogue: speech recognition, subtitle timing
and editing, SRT export, Premiere subtitle delivery, and animated subtitle
styles are selectable capabilities if the product exposes them as separate
licensed activities. The final catalogue and capability boundaries must be
versioned and published by the product; translated display names are never used
as authorization identifiers.
Rules:
- The core may read approved source media only.
- All generated files go to a dedicated output/project directory.
- It must not expose source-file delete, rename, move, overwrite or write APIs.
- Analysis tasks must be declared by the selected profile and executed only
  when required. The app must not run all profile-specific analysis branches
  for every project.

## 2. Creative Profiles

The user selects exactly one active profile per project:
- Wedding
- Commercial
- Product
- Social Media
- Automotive
- Events
- Custom

The catalogue may contain every profile, but only the selected profile's
analysis modules and settings are active. Profiles are configuration modules,
not seven simultaneous analysis jobs.

Implemented profile selection currently applies sequence format and can now
skip camera-audio sync for profiles that do not request it. Scene detection
and quality scoring remain common required steps. Beat-aware editing,
speech-aware editing, object/product understanding, motion-aware selection,
transition application and color-look processing are not yet implemented.

Custom profile settings must be project-local. Changing a profile in one
project must not silently rewrite another project's settings.

## 3. Premiere Integration

Target workflow:
1. AI Editor detects a supported Premiere installation.
2. User presses one clearly named Connect button.
3. AI Editor starts its local bridge and provides a short connection status.
4. The Premiere panel pairs with the local bridge without requiring the user
   to copy technical tokens manually in the normal path.
5. AI Editor sends a validated import package.
6. Premiere shows a clear confirmation before importing.
7. The panel reports import status and any error in plain language.

Capabilities to complete:
- Media import and relinking.
- Sequence creation from the selected profile.
- Multi-track timeline assembly.
- Track layout and clip placement.
- Timeline verification and safe re-import.
- Render queue submission, progress and completion reporting.

The bridge must remain loopback-only, authenticated, origin-restricted and
bounded. It must never silently alter an open Premiere project. A user must
confirm project import or replacement. The current bridge queues an XML import;
full timeline and render control are not yet implemented.

## 4. License Manager

Plans:
- Free trial: exactly five days, once per authenticated account.
- Monthly subscription.
- Annual subscription.

Requirements:
- Account login and account verification.
- Unique activation code per paid subscription.
- Activation code stored server-side as a hash, shown to the subscriber only
  when issued, and bound to the subscriber account on activation.
- Device activation seats controlled by the server.
- Device deactivation and recovery through account support.
- Signed Ed25519 entitlements; private signing keys remain server-side.
- Existing projects and exports remain accessible after expiry.
- New jobs and exports require an active entitlement.
- Offline work is permitted with a valid signed entitlement. Monthly and
  yearly paid plans receive a three-day offline-only grace period after expiry;
  the five-day trial receives no grace extension. Online server-confirmed expiry
  blocks new jobs and exports immediately.
- Revocation and payment changes take effect on the next successful server
  sync when the client has been offline.

Security limitation: a desktop installation identifier is not a hardware
security boundary by itself. Production activation must protect local
credentials using Windows DPAPI or an equivalent OS secure store and re-check
the device seat on the server. Offline expiry also depends on a trustworthy
local clock unless a protected last-server-time mechanism is added.

Current implementation:
- Five-day trial issuance primitive and one-trial-per-account SQLite registry.
- Ed25519 signed entitlement verification.
- Paid subscription registry with unique activation codes, account binding,
  configurable device seats, device deactivation, key rotation and revocation.
- The registry is a backend service layer only. Login, public API, admin
  authentication, payment webhook and deployment are not connected.

## 5. Admin Panel

Staff-only capabilities:
- Search and view subscribers.
- View plan, start/end dates, payment reference and status.
- Issue or renew a paid subscription after trusted payment confirmation.
- View active and previously activated devices.
- Deactivate a device, revoke a subscription, or restore a valid subscription.
- View activation and renewal audit events.
- Reissue a lost activation code only through a controlled rotation process.
- Never display stored activation-key hashes as usable keys.
- Role-based access, strong admin authentication, audit log and rate limits.

The SQLite registry provides the core operations. A secure admin API and UI
are not yet implemented. No unauthenticated admin endpoint may be exposed.

## 6. Updater

Requirements:
- Check signed release manifests and show a clear update notification.
- Display version, release notes, package size and required restart.
- Download only over HTTPS and verify Ed25519 signature, size and SHA-256.
- Stage packages outside source-media and user-project folders.
- Install only files owned by the AI Editor application in its installation
  directory. Never recursively replace the user's folders.
- Never delete, rename, move or overwrite original media, user projects,
  exports, presets or other user-created files.
- Preserve user configuration and project metadata across updates.
- Back up the previous application version and support rollback.
- If verification or installation fails, keep the previous working version.
- Update models and creative profiles independently when possible.
- Do not run unsigned scripts or arbitrary commands from a release manifest.

Current implementation verifies manifests and stages packages only. Notification,
installation, backup, rollback and model activation are not yet implemented.
These must be completed before enabling automatic updates.

## 7. Original-media protection

This is a release-blocking invariant:
- Source paths are allowlisted and resolved before access.
- Source media opens read-only.
- Only the output writer may create application-generated files.
- No source delete, rename, move, overwrite or write operation is exposed.
- Output and source roots must never overlap.
- Any source-integrity mismatch stops the current operation.
- Original media is never included in update or license uploads.
- All tests use synthetic files or temporary folders.
- Real-media tests require explicit, per-file user approval.

The existing protection policy, SourceReader and SafeWriter already enforce
read-only source access, output-only writes and no-clobber writes in the core.
Continue adding tests around every new workflow.

## Release gates

Do not call the application complete until all of the following are true:
1. All seven profiles have their own tested analysis plans and editing behavior.
2. Premiere import, timeline, multi-track and render workflows pass integration tests.
3. License API, authentication, activation, device management and payments are deployed.
4. Admin panel has role-based access and audit logs.
5. Updater notification, verified installation, backup and rollback pass tests.
6. Source-protection tests prove no source write/delete/move/rename is possible
   through application code paths.
7. Full virtual test suite passes before any approved practical media test.
