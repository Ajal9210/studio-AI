# Cloud API and desktop licensing reconciliation

Date: 2026-11-15
Status: Architecture review, not a production implementation.

## Executive finding

Studio AI already has a functioning Cloud API account/device/subscription data layer. The desktop licensing drafts must be reconciled with it before adding more tables or endpoints. The current Cloud API schema and the desktop signed-license schema describe overlapping but not yet compatible concepts.

Do not create a second independent Account, Subscription, Device, or FeatureEntitlement system.

## Existing Cloud API implementation

Current files on `feature/cloud-web-desktop-integration`:

- `cloud-api/app/models/entities.py`
- `cloud-api/app/api/licenses.py`
- `cloud-api/app/api/devices.py`
- `cloud-api/app/core/licensing.py`
- `cloud-api/app/core/database.py`

Existing tables include:

| Existing entity | Current role |
|---|---|
| `User` | Account identity, email, password hash, Google subject |
| `Subscription` | User subscription status, plan code, add-on count, provider reference, period end |
| `FeatureEntitlement` | Per-user feature selection flags |
| `LicenseEvent` | Add-on/license-related event record |
| `Device` | Per-user registered device and capability heartbeat |
| `UserSession` | Authenticated account session |
| `CloudTask` | Cloud task metadata and task lifecycle |

The Cloud API also has feature-slot logic: three base slots, three slots per add-on, maximum twelve; its current eligible feature identifiers are ten internal Studio AI modules.

## Compatibility gaps

### 1. Plan identifiers do not match

Desktop signed claims currently allow only `trial`, `monthly`, and `yearly`.

Cloud API subscriptions default to `plan_code="starter"` and have an independent `status` field, with account UI fields such as `subscription_status`, `addon_count`, and `slot_limit`.

Required action: define one canonical plan catalogue and explicit mapping/versioning before connecting the desktop signer. Do not silently reinterpret `starter` as `trial` or `free`.

### 2. Feature selection is not the same as signed entitlement

The Cloud API's `PUT /licenses/me` lets an authenticated user choose up to their current feature-slot capacity. This is currently a user-editable selection mechanism.

That selection must not be treated as proof of payment or as an authoritative paid entitlement. A client must not be able to grant itself premium capabilities merely by selecting feature codes.

Required action:
- Separate user-selected active modules/preferences from server-granted entitlement.
- Introduce a server-authoritative grant source tied to verified subscription/payment state.
- Make the signing service issue only capabilities derived from that grant source.
- Keep UI selection and capacity calculations separate from security authorization.

### 3. Feature catalogues are different

Cloud API internal module IDs include `media_analyzer`, `scene_intelligence`, `synchronization`, `quality_control`, `creative_director`, `editing_engine`, `motion_engine`, `audio_engine`, `text_engine`, and `quality_inspector`.

Desktop product capability candidates use keys such as `project.open`, `ai.jobs.start`, `sync.multicam`, `bridge.premiere`, `render.local`, and `cloud.tasks`.

Required action: maintain two related but distinct catalogues:
1. user-facing modules/features for UI selection and capacity;
2. security capabilities/limits for signed authorization.

Define an explicit versioned mapping between them. Never infer authorization from a display label or a module slot.

### 4. Device identity needs a single contract

Cloud API `Device.device_key` stores the device identifier sent by the desktop. Desktop license claims use a pseudonymous Windows MachineGuid-derived value prefixed with `win-`.

Required action: document one canonical device ID format, normalization, ownership, replacement, and transfer rules. Do not store raw MachineGuid or other raw hardware identifiers in Cloud API tables.

### 5. Production migrations are not ready

`initialize_development_schema()` creates tables only outside production. Production startup does not run migrations.

Required action: introduce a versioned migration workflow and migration tests before production schema changes. Do not rely on `create_all` for production upgrades.

### 6. Current API does not yet issue signed desktop licenses

The Cloud API has account sessions, subscription records, feature selections, registered devices, and cloud tasks. It does not yet provide the full one-time activation, renewal, device transfer, revocation, idempotency, webhook inbox, or isolated Ed25519 signing workflow described in the licensing drafts.

Required action: extend the existing Cloud API domain rather than building a parallel service. Keep the private signing key in a separate signing boundary/HSM; it must never be present in the desktop app or public API process configuration.

## Recommended canonical architecture

1. `User` remains the account identity.
2. Existing `Subscription` remains the commercial subscription record, with a versioned plan catalogue and provider lifecycle mapping.
3. Existing `Device` remains the registered installation record, with a canonical pseudonymous device identifier.
4. User-selected modules remain preferences/selections only.
5. Add a distinct server-authoritative entitlement grant/decision model, linked to the subscription and plan catalogue.
6. Add device activation history as a separate lifecycle record only if the current Device row cannot represent multiple historical activations safely.
7. Add idempotency and webhook inbox records for mutation and provider event processing.
8. Add license issuance records/audit metadata and key metadata. Keep private signing material outside the API database and outside the API process.
9. Desktop receives a signed, device-bound token. It verifies signature, schema, device, and validity locally.
10. Project open and read-only inspection remain available even when paid job entitlement is unavailable.

## Implementation sequence

1. Inventory all current Cloud API routes, auth/session semantics, schema, and tests.
2. Write a versioned plan and capability catalogue with explicit mapping from current module identifiers.
3. Separate user selection from paid authorization in API/service code and tests.
4. Add migrations for only the genuinely missing entities/columns.
5. Implement transaction-safe device activation, idempotency, and audit.
6. Implement webhook inbox and provider reconciliation only after a payment provider is selected.
7. Implement a separately isolated signing service and public-key rotation process.
8. Add desktop API client and signed-token refresh only after staging environment and publisher trust roots exist.
9. Run synthetic tests first; do not use real billing, real user media, or real Premiere workflows without explicit approval.

## Current status and safety

- This document is a design reconciliation only.
- No database migration, Cloud API route, signing key, payment provider, or production service was changed.
- No user media or Premiere project was accessed.
- Do not enforce plan restrictions until the product-owner matrix is approved.
