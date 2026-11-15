# Cloud API licensing and account security review

Date: 2026-11-15
Branch reviewed: feature/cloud-web-desktop-integration
Review type: static source review only. No live API, database, account, or user data was accessed.

## Scope

Reviewed:
- cloud-api/app/models/entities.py
- cloud-api/app/api/licenses.py
- cloud-api/app/api/devices.py
- cloud-api/app/api/auth.py
- cloud-api/app/api/tasks.py
- cloud-api/app/core/database.py
- cloud-api/app/main.py
- cloud-api/app/core/licensing.py

## Findings

### High priority: device registration is not license activation

POST /devices/register authenticates the user session and creates or updates a Device row. It does not check a signed license, subscription eligibility, or an approved concurrent-device limit.

Impact:
- A signed-in account can register multiple distinct device IDs.
- The Device table currently represents registered clients/heartbeats, not necessarily paid license activations.
- It cannot yet be used as the authoritative device-limit enforcement mechanism.

Required design:
- Keep device registration/heartbeat separate from license activation.
- Add an explicit server-authoritative activation state and policy.
- Enforce concurrent activation limits transactionally, with account/license row locking or equivalent.
- Preserve historical deactivation records.
- Do not silently convert existing registered devices into paid activations.

### High priority: module selection is not entitlement authorization

PUT /licenses/me lets an authenticated user select feature codes within the capacity computed from their Subscription.addon_count. This is a user preference/selection mechanism.

Impact:
- Selected feature rows do not prove payment or grant signed license claims.
- The current API must not use enabled FeatureEntitlement rows as the sole authorization source for premium jobs or token issuance.

Required design:
- Rename or document the current concept as selected modules/preferences.
- Add a separate server-authoritative entitlement grant/decision derived from verified subscription state.
- The signer must derive claims only from that authoritative grant.
- Keep UI module selection independent from authorization checks.

### High priority: subscription lifecycle is incomplete

The Subscription model contains status, plan_code, addon_count, provider, provider_reference, and current_period_end. The reviewed API does not include payment-provider webhook reconciliation, signed token issuance, refresh, revocation, or device transfer workflows.

Required design:
- Define canonical plan/status enums and allowed state transitions.
- Add provider webhook signature verification and durable event deduplication after a provider is selected.
- Make all state-changing operations idempotent.
- Record immutable audit events for subscription and activation changes.
- Do not trust desktop-supplied payment state.

### Medium priority: email verification is not enforced by login

The registration flow creates an EmailVerification record and reports that verification is required, but POST /auth/login and POST /auth/desktop/login authenticate password and active account without checking email_verified_at.

Impact:
- An account can obtain web or desktop sessions before the email is verified, despite the registration response saying verification is required.
- Whether this is intended is a product/security policy decision, but the current behavior and UI contract are inconsistent.

Required design:
- Decide whether verified email is mandatory for account sessions, desktop sessions, or only sensitive operations.
- Enforce the approved policy consistently in both login routes.
- Add tests for unverified, verified, inactive, and linked Google accounts.
- Do not change login behavior until product policy is confirmed, because it may affect current users and onboarding.

### Medium priority: mutation idempotency and rate limits are not visible in the reviewed routes

The reviewed auth, license selection, and device registration routes do not show a shared Idempotency-Key mechanism or per-account/IP rate-limiting dependency.

Required design:
- Add bounded rate limits for registration, login, email verification, device activation, and transfer.
- Add idempotency for activation, deactivation, transfer, subscription mutations, and webhook processing.
- Do not add idempotency blindly to ordinary heartbeat updates.
- Use a durable unique constraint and request hash for mutation replay protection.

### Medium priority: production migration workflow is missing from the reviewed database module

initialize_development_schema() calls Base.metadata.create_all only outside production and includes ad hoc SQLite ALTER TABLE compatibility changes. Production startup does not apply schema migrations.

Required design:
- Adopt versioned migrations with reviewable upgrade and rollback strategy.
- Add migration tests against a clean database and a prior-version database.
- Keep production schema changes out of application startup.
- Do not deploy new ORM models until migration scripts exist.

### Medium priority: CORS configuration must be reconciled with the proxy and cookie contract

The FastAPI app allows credentials and configured origins, but the reviewed middleware lists only GET, POST, and PUT methods and Authorization/Content-Type headers. If the browser uses additional methods or introduces Idempotency-Key, preflight behavior must be verified.

Required design:
- Keep the allowlist explicit and environment-specific.
- Confirm same-origin proxy behavior and cookie path /api/v1.
- Add OPTIONS/preflight integration tests for every required method/header combination.
- Do not widen CORS to wildcard origins when credentials are enabled.

## What is already good

- Passwords are stored as hashes, not plaintext.
- Session tokens are stored as digests.
- User sessions have expiry and revocation timestamps.
- Device records are scoped by user and unique (user_id, device_key).
- Device registration validates device ID syntax and capability allowlists.
- Cloud task metadata rejects common local filesystem paths and raw media/file payload keys.
- Production refuses the default session secret.
- Production does not auto-create ORM tables at startup.

These controls are useful foundations, but they do not replace license activation, paid entitlement authorization, or production migrations.

## Recommended implementation order

1. Confirm account verification policy and device policy.
2. Define canonical plan/status catalogue and distinguish module selections from security entitlements.
3. Add versioned migrations for only the missing activation, grant, idempotency, webhook, and audit entities.
4. Implement transaction-safe activation and device transfer.
5. Add the isolated Ed25519 signing boundary and trusted public-key lifecycle.
6. Add provider webhook processing after payment provider selection.
7. Add desktop activation/refresh client only after staging and key trust are available.
8. Add route-level security tests and API contract tests.
9. Keep tests synthetic. Do not activate real billing, use customer media, or import into Premiere without explicit approval.

## Non-actions and safety

- No source code routes, database models, or authentication behavior were modified by this review.
- No schema migration or server deployment was performed.
- No real user account, token, device, payment, or media was accessed.
- No subscription restrictions were introduced.
