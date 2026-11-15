# Studio AI licensing service API contract

Status: Draft 1, desktop-side implementation not connected to a server.

## Goals and trust boundaries

- The desktop app never receives payment-card data and never decides whether a payment succeeded.
- The licensing service is authoritative for account, subscription, device activation, renewal, cancellation, and revocation state.
- The desktop app accepts only Ed25519-signed license tokens issued by a publisher key already trusted by that build.
- The private signing key stays in a server-side signing service or HSM. It must never be shipped in Studio AI, environment files, Git, or desktop configuration.
- A successful HTTP response is not itself an entitlement. The desktop verifies the signed token, device binding, validity period, and entitlement claims.
- Project opening and read-only inspection remain available when a subscription expires. Any paid-job restrictions must be enforced at the job boundary after the product tier matrix is approved.
- No real payment provider, server, account login, renewal, revocation, or activation endpoint is connected by this document.

## API conventions

Base path: `/v1`.

- HTTPS only. Reject redirects to non-HTTPS origins.
- JSON request and response bodies; UTF-8.
- Every mutating request carries an `Idempotency-Key` UUID. Repeating the same key and same body returns the original result; reusing it with a different body returns `409 idempotency_conflict`.
- Responses include `request_id` and server UTC time in RFC 3339 format.
- Never log activation codes, bearer tokens, full signed license tokens, passwords, or payment details.
- Rate-limit activation, authentication, and device-transfer operations.
- Desktop retries only transient network failures with bounded exponential backoff and jitter. It must not retry a declined payment or invalid activation indefinitely.

## Proposed endpoints

### 1. Activate a device

`POST /v1/licenses/activate`

Request:
```json
{
  "activation_code": "one-time-code",
  "device_id": "win-<sha256>",
  "device_label": "DESKTOP-EXAMPLE",
  "app_version": "x.y.z"
}
```

Success: `201 Created`
```json
{
  "request_id": "uuid",
  "server_time": "2026-11-15T12:00:00Z",
  "license_token": "<Ed25519 signed token>",
  "activation": {
    "activation_id": "opaque-id",
    "license_id": "opaque-id",
    "device_id": "win-<sha256>",
    "status": "active"
  }
}
```

The activation code is single-use, short-lived, and exchanged only over HTTPS. The server checks account status, payment state, device limits, and activation policy before signing a token. The code is not stored by the desktop after successful exchange.

### 2. Refresh or renew entitlement

`POST /v1/licenses/refresh`

Request:
```json
{
  "license_id": "opaque-id",
  "device_id": "win-<sha256>",
  "current_token": "<current signed token>",
  "app_version": "x.y.z"
}
```

The server authenticates the current signed token, checks current subscription/payment state and device activation, then returns a newly signed token. A paid period extension changes the signed period and causes the desktop Bridge pairing credential to rotate exactly once for that new period. A refresh within the same period is idempotent and must not rotate pairing.

### 3. Read account/device entitlement status

`GET /v1/licenses/status`

Authorization: current signed token in the HTTPS Authorization header.

Response includes only non-secret status: account/license identifiers, plan, device activation state, current period end, subscription state, and whether a newer token is available. The desktop must not treat this response as signed entitlement unless the response itself is signed or accompanied by a newly verified license token.

### 4. Deactivate this device

`POST /v1/licenses/deactivate`

Request contains `license_id`, `device_id`, and an idempotency key. Deactivation is authenticated and confirmed by the server. It does not delete local project files, source media, output files, or Premiere projects. Local credential cleanup must be a separate explicit user action after server confirmation.

### 5. Transfer or replace a device

`POST /v1/licenses/device-transfer`

This is a separate account-authorized operation. The server enforces the published device limit, transfer cooldown, and any user verification. The desktop must not silently rewrite its device identity or copy a license token to another PC.

### 6. Trusted public-key metadata

A release build embeds publisher public keys. If online key rotation is supported later, updates must be authenticated by a separately pinned root key or delivered through a signed application update. A keyset fetched over HTTPS alone is not trusted. Unknown key IDs fail closed.

### 7. Revocation

The server may revoke a license, device activation, or signing key. Online refresh/status must communicate revocation in an authenticated response and, where needed, return a signed revocation statement. Offline clients cannot learn an immediate server-side revocation; this limitation must be stated honestly. Token lifetime and offline grace must be chosen to balance availability and revocation latency.

## Error contract

Use stable machine-readable codes, not UI text, for example:

- `activation_code_invalid`
- `activation_code_expired`
- `payment_required`
- `subscription_cancelled`
- `subscription_expired`
- `device_limit_reached`
- `device_not_activated`
- `device_transfer_required`
- `license_revoked`
- `signing_key_revoked`
- `idempotency_conflict`
- `rate_limited`
- `service_unavailable`

The client maps these codes to localized user messages. Unknown codes fail safely without exposing server internals.

## Desktop acceptance rules

1. Verify Ed25519 signature against a trusted publisher key before reading claims as trusted.
2. Verify device binding and token time window.
3. Reject unknown schema versions, unknown critical claims, malformed tokens, and revoked keys.
4. Persist the signed token with Windows DPAPI and atomic file replacement.
5. Keep the license token separate from the Premiere Bridge pairing token.
6. Never create or rotate a Bridge credential from an unverified token.
7. Never treat an HTTP 200 response, local clock alone, or payment-provider callback from the desktop as proof of payment.
8. Preserve the current source/output protection policy. Licensing failures must not delete, move, rename, or overwrite user files.
9. Project open/read-only inspection must remain available even when paid-job entitlement is unavailable.
10. Do not activate real billing or server calls until the publisher key, backend, privacy notice, support flow, and recovery procedure are deployed.

## Decisions required before production

These are intentionally unresolved rather than guessed:

- Exact feature matrix for trial, monthly, and yearly plans.
- Whether a free local tier exists and which operations it includes.
- Concurrent device count, device transfer limits, and cooldown.
- Activation-code delivery and account authentication method.
- Payment provider, supported currencies, taxes, refunds, chargebacks, and cancellation behavior.
- Token lifetime, online refresh cadence, offline grace, and revocation latency.
- Signing-key rotation, emergency revocation, backup, and HSM ownership.
- Data retention, account deletion, privacy notice, and support/recovery process.

## Integration sequence

1. Approve plan/feature matrix and device policy.
2. Implement server persistence and authenticated account endpoints.
3. Integrate the chosen payment provider server-side, including signed webhook verification and idempotent event processing.
4. Deploy a signing service isolated from the public API and provision only its public key in a release build.
5. Add desktop HTTPS client with strict origin, timeout, response-size, and retry limits.
6. Add online refresh and signed revocation handling.
7. Add entitlement checks to approved paid job entry points without blocking project viewing.
8. Run synthetic Ed25519/API contract tests, then a dedicated staging environment test.
9. Only after staging acceptance, schedule real billing and Premiere integration tests with explicit user approval.

## Current implementation mapping

- Desktop signed-token verification: `src/wedding_editor/licensing/verifier.py`.
- Windows DPAPI token storage and local runtime: `src/wedding_editor/licensing/runtime.py`.
- Bridge credential rotation by signed billing period: `src/wedding_editor/licensing/bridge_activation.py` and `src/wedding_editor/bridge_pairing.py`.
- Production trusted key map remains intentionally empty: `src/wedding_editor/licensing/trusted_keys.py`.
- No API client or server endpoint is currently connected.
