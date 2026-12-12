# Wedding AI Editor Ecosystem Architecture v1

Status: Draft architecture baseline
Date: 2026-11-15
Repository: D:\\Projects\\wedding-ai-editor
Scope: public website, customer account portal, licensing API, desktop integration

## 1. Goals

Build one connected KARIMOV PRODUCTION product ecosystem around the existing local-first AI Editor. The website, customer portal, licensing service, release service and desktop application share account and entitlement identity, but do not share access to user media.

Non-goals for this phase:
- Do not replace or rewrite the existing desktop application.
- Do not upload source photos, video, audio, Premiere projects, edit decisions or local media paths.
- Do not enable automatic installation or execution of desktop updates.
- Do not deploy public endpoints or expose admin operations before security review.

## 2. Existing implementation discovered

The repository already contains:
- `backend/licensing/authority.py`: server-side Ed25519 entitlement signing.
- `backend/licensing/trial_registry.py`: one three-day trial claim per account, SQLite.
- `backend/licensing/subscription_registry.py`: paid activation keys, account binding, configurable device seats, deactivation, rotation and revocation, SQLite.
- `backend/updates/authority.py`: Ed25519 update-manifest signing.
- `src/wedding_editor/licensing/`: desktop-side public-key verification and access decisions.
- `src/wedding_editor/updater/`: signed manifest verification and hash-verified package staging.
- `docs/licensing-contract.md` and `docs/updater-contract.md`: existing security contracts.

These are service primitives and contracts, not a deployed web service. Account registration/login, email verification, password recovery, public HTTPS API, payment webhooks, staff authentication, admin UI and production deployment are not implemented.

Important gap: the current signed LicenseClaims model binds license, account, device, plan and expiry, but does not yet carry the user-selected capability catalogue and add-on slot entitlements. That contract must be versioned before the portal can become authoritative for feature selection.

## 3. Proposed system topology

1. Public website and customer portal: Next.js + TypeScript.
2. Public API: FastAPI, deployed as a separate service from the desktop application.
3. Production database: PostgreSQL. Keep the current SQLite registries as local/test service primitives until repository interfaces and migration tests exist.
4. Background work: begin without a queue. Add a worker only for email delivery, payment reconciliation or other jobs that demonstrably need it.
5. Static release/package storage: HTTPS object storage or CDN. Store signed application packages and manifests only.
6. Observability: structured application logs, health checks and security audit events. Never log passwords, activation keys, session cookies, private keys or media content.

The proposed web stack is a design decision for this ecosystem only. It does not add dependencies to the desktop application's Python 3.12 environment.

## 4. Logical services and boundaries

### Website
- Product overview, features, supported workflows and system requirements.
- Pricing and plan comparison.
- Download page with signed release information.
- Documentation, support and service status.
- Language-ready UI: Uzbek, Russian and English.

### Customer portal
- Registration, login, email verification and password reset.
- Profile and account security.
- Subscription status, plan and payment history.
- Activation key reveal only at issuance; never reveal stored key hashes.
- Device list, seat status and supported deactivation/recovery flow.
- Feature catalogue with all eligible activities visible.
- User selects any three base activities, then may add three slots per purchased add-on, up to twelve total. No forced bundle.
- Existing projects and exports remain accessible after expiry or feature deselection.

### Licensing API
- Authenticated account and device endpoints.
- Trial claim, activation, entitlement refresh and device management.
- Server-authoritative capability catalogue, add-on ownership, expiry and revocation.
- Signed Ed25519 entitlement responses.
- Staff-only subscription issuance, renewal, revocation, key rotation and audit operations.
- Payment status accepted only from verified provider webhooks or a trusted staff workflow.

### Release service
- Publish signed release manifests and immutable packages.
- HTTPS-only downloads, byte length and SHA-256 verification.
- Stable and beta channels.
- No arbitrary scripts or commands in release metadata.
- Installer, rollback and update notifications remain disabled until separately implemented and tested.

### Desktop client
- Uses an account login flow and device-bound entitlement.
- Contains public verification keys only. Private signing keys remain server-side.
- Sends only account/session, device, app version and entitlement metadata.
- Never sends source media, project files, file paths, thumbnails, transcripts or edit metadata to the website or licensing API.
- Continues to open existing projects and exports when a subscription expires.
- Online server-confirmed expiry blocks new licensed jobs/exports; offline behavior follows the existing contract.

## 5. API surface proposal

All routes are versioned under `/api/v1`. Names below are design targets, not live endpoints.

Public/customer:
- `POST /auth/register`
- `POST /auth/login`
- `POST /auth/logout`
- `POST /auth/verify-email`
- `POST /auth/password/forgot`
- `POST /auth/password/reset`
- `GET /me`
- `GET /me/subscription`
- `GET /me/devices`
- `POST /me/devices/{device_id}/deactivate`
- `GET /catalog/capabilities`
- `PUT /me/entitlements/selection`
- `POST /licenses/trial/claim`
- `POST /licenses/activate`
- `POST /licenses/refresh`
- `GET /releases/latest?channel=stable`

Payment:
- `POST /webhooks/payments/{provider}` with signature verification, idempotency and replay protection.

Staff-only:
- `POST /admin/subscriptions`
- `POST /admin/subscriptions/{id}/revoke`
- `POST /admin/subscriptions/{id}/rotate-key`
- `GET /admin/subscriptions`
- `GET /admin/audit-events`

Every route must have an explicit authentication and authorization rule. Admin routes must not be reachable by customer roles.

## 6. Security baseline

- HTTPS only; HSTS in production.
- Password hashing with Argon2id and unique salts.
- Short-lived access sessions, secure HttpOnly SameSite cookies, CSRF protection and session rotation.
- Email verification and rate limits on login, reset, activation and trial claims.
- MFA required for staff/admin accounts.
- Role-based access control and immutable audit records for privileged actions.
- Payment webhooks require provider signature verification, idempotency keys and replay protection.
- Ed25519 private keys stored in a managed secret store or HSM-backed service, never in the web bundle, desktop package or repository.
- Key IDs and rotation overlap supported by desktop public-key trust configuration.
- PostgreSQL backups encrypted, access restricted and restoration tested.
- No production secrets in source control, logs or client-side code.
- Data minimization and retention policy for account and payment metadata.
- No media upload endpoint in the licensing/account service.

## 7. Core data model proposal

- accounts: account ID, normalized email, password hash, verification state, created/updated timestamps.
- sessions: hashed session identifier, account ID, expiry, revocation and device metadata.
- subscriptions: existing plan/status/expiry/payment reference/device-seat concepts.
- activation_keys: subscription ID, key hash, issued/rotated timestamps. Plaintext key is shown once only.
- devices: account/subscription binding, device ID, activation and last-seen status.
- trial_claims: one claim per authenticated account, exactly three days.
- capability_catalogue: stable capability ID, catalogue version, eligibility and display metadata.
- entitlement_selections: account/subscription, selected capability IDs, catalogue version and audit timestamps.
- add_on_licenses: add-on ID, base subscription ID, account ID, slot count, status and expiry.
- payment_events: provider event ID, verified state, idempotency and processing result.
- audit_events: actor, action, target, timestamp, request correlation ID and safe metadata.
- releases: channel, version, signed manifest location, publication status.

Never store plaintext passwords, plaintext activation keys after one-time issuance, or user media.

## 8. Deployment separation

- Website frontend: public internet.
- API: private application network behind HTTPS ingress.
- PostgreSQL: private network only, no public database port.
- Signing service/keys: restricted server-side execution identity.
- Release storage: read-only public delivery of signed artifacts; publishing credentials restricted.
- Admin portal: staff authentication and MFA.
- Development, staging and production use separate databases, keys, payment credentials and domains.

Do not choose a production domain, hosting provider, payment provider or public deployment target until the owner confirms those decisions.

## 9. Delivery phases and gates

Phase E0 - Architecture and inventory:
- Record current modules and security boundaries.
- Define API contracts, data model, threat model and capability claim version.
- Confirm no collision with the existing desktop package and local-first media model.

Phase E1 - Isolated API foundation:
- Create a separate ecosystem service workspace and environment.
- Implement health endpoint, configuration validation and database migration baseline.
- No production secrets, real payments or public deployment.

Phase E2 - Accounts:
- Registration, login, email verification, password reset, sessions and rate limits.
- Automated tests with synthetic accounts only.

Phase E3 - Licensing integration:
- Wrap existing registry service methods behind authenticated API routes.
- Add capability catalogue and add-on entitlement claims through a versioned schema.
- Test account binding, device seats, expiry, revocation, offline rules and project preservation.

Phase E4 - Customer portal and public site:
- Website pages, account dashboard, subscriptions, devices, feature selection and downloads.
- Accessibility, responsive layout and localization checks.

Phase E5 - Payments and staff console:
- Provider sandbox only first.
- Signed webhook validation, idempotency, staff MFA, RBAC and audit.
- Production billing remains disabled until end-to-end review.

Phase E6 - Desktop integration:
- Desktop login and entitlement sync against staging API.
- Test on synthetic projects and a separate test installation.
- Never run test renders on the main editing workstation or use Abdulloh's machine for heavy rendering.

Phase E7 - Release and production readiness:
- Signed release publishing, HTTPS deployment, monitoring, backups and recovery tests.
- Independent security review and explicit owner approval before public launch.

## 10. Non-negotiable source-media protection

- Original photos, videos and audio are never deleted, moved, renamed, overwritten or modified.
- The ecosystem has no API for reading or uploading user media.
- Licensing and update checks exchange metadata only.
- Tests use synthetic accounts, synthetic media and temporary directories.
- Desktop integration tests use a separate test installation and output root.
- No test may interrupt Premiere Pro or an active wedding edit.
- Any source-integrity mismatch stops the affected operation.

## 11. Immediate next implementation task

Before coding the public API, prepare the E1 isolated workspace plan and inspect the current backend test coverage. The first implementation must be additive and isolated; do not alter the desktop core, current license verifier, updater, user configuration or existing project data as part of website scaffolding.

## 12. Decisions requiring owner approval before public launch

- Official domain and brand naming.
- Hosting provider and deployment region.
- Payment provider and accepted currencies.
- Email delivery provider and sender domain.
- Privacy policy, terms, retention periods and support contact.
- Final capability catalogue and add-on pricing.
- Production signing-key custody and operational recovery procedure.


## 13. Initial baseline verification (2026-11-15)

On DESKTOP-LTHK13D, the existing Python 3.12 project environment ran these isolated tests:
- `tests/unit/test_licensing.py`
- `tests/unit/test_manifest.py`
- `tests/unit/test_updater.py`

Result: **56 passed in 5.51s**, exit code 0. The run used synthetic fixtures and temporary test directories, with Python bytecode and pytest cache disabled. No real media, Premiere project, payment provider or public endpoint was used.

This validates the existing signing, entitlement-verification, registry and update-manifest foundations covered by those tests. It does not validate account authentication, public API, portal, payments, production database, admin UI or deployment, which do not yet exist.
