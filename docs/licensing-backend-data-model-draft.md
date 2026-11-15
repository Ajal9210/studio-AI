# Licensing backend persistence model (draft)

Status: Architecture draft only. No database, API server, payment provider, or signing service has been implemented by this document.

## 1. Design principles

- The licensing service is authoritative for accounts, subscriptions, payments, device activations, and revocation.
- The desktop receives only short-lived activation codes and signed license tokens. It never stores payment-card data.
- The Ed25519 private signing key is held by an isolated signing service or HSM. It is never stored in the application database as plaintext or shipped to desktop clients.
- Every state-changing API call is authenticated, authorized, rate-limited, and idempotent.
- Subscription and device-limit decisions must be made transactionally to prevent concurrent activation races.
- Keep project opening and read-only inspection independent from paid-job entitlements.
- Do not introduce feature restrictions until the product-owner matrix is approved.

## 2. Proposed logical entities

| Entity | Purpose | Key fields (illustrative) |
|---|---|---|
| Account | User/account identity | account_id, auth_subject, status, created_at, deleted_at |
| Subscription | Commercial plan and lifecycle | subscription_id, account_id, plan_code, status, period_start, period_end, cancel_at_period_end |
| Payment reference | Provider-side payment linkage only | payment_ref_id, account_id, provider, provider_customer_ref, provider_subscription_ref |
| Device activation | One account/license on one installation | activation_id, license_id, account_id, device_id_hash, device_label, status, activated_at, deactivated_at |
| License | Entitlement identity and current period | license_id, account_id, subscription_id, plan_code, status |
| Activation code | One-time exchange secret | code_hash, license_id, expires_at, consumed_at, attempts, created_at |
| Signing key metadata | Public key lifecycle metadata | key_id, algorithm, public_key, status, not_before, not_after, revoked_at |
| Idempotency record | Exactly-once mutation response | account_id, operation, idempotency_key, request_hash, response_status, response_body_ref, expires_at |
| Webhook inbox | Provider event deduplication | provider, event_id, payload_hash, signature_verified_at, processed_at, processing_status |
| Audit event | Security and account lifecycle trail | event_id, account_id, actor_type, event_type, object_id, created_at, correlation_id |

Names and columns are proposals, not a migration specification. Exact types, indexes, retention, and provider mapping must be finalized during implementation.

## 3. Constraints and indexes

1. `Account.auth_subject` is unique within the identity provider namespace.
2. `Subscription` references exactly one account. A subscription state transition is recorded with an immutable audit event.
3. A device activation is unique for the active tuple `(license_id, device_id_hash)`. Deactivated rows remain as audit history.
4. Active device count is checked and incremented in one database transaction with a row lock or equivalent serializable operation.
5. Activation-code storage contains only a cryptographic hash, never the plaintext code. The code is single-use and expires quickly.
6. Idempotency uniqueness is scoped by `(account_id, operation, idempotency_key)`. Reuse with a different request hash returns a conflict.
7. Webhook events are unique by `(provider, event_id)`; signature verification happens before an event can affect subscription state.
8. Signing key identifiers are unique. Revoked keys cannot issue new tokens.
9. Avoid storing raw device serial numbers or unnecessary machine attributes. The desktop-provided device identifier is already a pseudonymous hash and must still be treated as linkable data.
10. Never store card PAN, CVV, or raw payment credentials.

## 4. Activation transaction

Proposed transaction sequence:

1. Authenticate the account and validate the one-time activation code hash, expiry, attempt count, and unused state.
2. Lock the license/subscription row and confirm the account is eligible under the approved plan and payment policy.
3. Check current device activation count against the approved device limit.
4. Create or reactivate the device activation record, mark the activation code consumed, and create an audit event.
5. Commit the database transaction.
6. Ask the isolated signer to issue a signed token for the exact account, license, device, plan, feature claims, and validity period.
7. Return the token and opaque activation identifiers. If signing fails after the transaction, the operation must be safely retryable using the same idempotency key without consuming another code or creating another active device.

The production implementation should decide whether signing occurs inside a transactional outbox workflow or through a durable pending-issuance state. Do not pretend a database transaction can atomically commit with an external HSM.

## 5. Renewal and payment webhooks

- Verify provider webhook signatures against the provider's documented scheme before processing.
- Store each provider event in a webhook inbox with a unique provider event ID.
- Process duplicate deliveries idempotently.
- Treat provider events as input signals, not as desktop entitlements. Reconcile subscription state server-side and issue a new signed token only after the authoritative state transition.
- Handle out-of-order events, retries, chargebacks, refunds, cancellation-at-period-end, failed renewals, and disputed payments explicitly.
- Never accept a payment-success claim from the desktop client.
- Keep a durable audit record for every subscription state change and token issuance/revocation.

## 6. Device transfer and deactivation

- Device transfer is an explicit account-authorized operation, separate from activation.
- Apply the approved cooldown and verification policy on the server.
- Do not silently change a device ID or copy tokens between machines.
- Deactivation revokes server-side activation state. Local DPAPI token cleanup is a separate explicit desktop action after server confirmation.
- Preserve deactivated activation history for the approved retention period, then apply the account-deletion and privacy policy.

## 7. Signing service boundary

The public API must not possess exportable private signing material.

Suggested request from API to signer:
- license_id, account_id, device_id_hash
- plan_code and approved feature/limit claims
- issued_at, not_before, expires_at
- schema_version and key_id

The signer must independently validate the request's audience, allowed plan/claim schema, validity bounds, and caller identity. It returns a signed token plus key ID. The public API must not be able to request arbitrary claims outside the approved entitlement catalogue.

Operational requirements:
- key rotation with overlapping public-key trust periods;
- emergency key revocation and documented recovery;
- signing audit logs without recording full tokens;
- backup and HSM access control;
- separate staging and production keys;
- periodic restore and incident-response exercises.

## 8. Data minimization and privacy questions

Before production, define:
- account identity provider and minimum profile fields;
- whether device labels are optional and how long they are retained;
- data residency and hosting region;
- audit and webhook retention;
- account export and deletion process;
- support access controls and audit trail;
- processor/subprocessor disclosure and privacy notice;
- breach response and key-compromise procedure.

Do not collect source media, project files, or media fingerprints as part of licensing. License activation needs only the minimum device binding and entitlement metadata.

## 9. Unresolved product and engineering decisions

- Free local tier and exact feature matrix.
- Trial eligibility and whether the current five-day verifier policy is retained.
- Monthly/yearly plan definitions, price, currency, tax, refund, and cancellation policy.
- Device limit, transfer cooldown, lost-device recovery.
- Authentication and activation-code delivery method.
- Payment provider and supported countries/currencies.
- Token lifetime, refresh cadence, offline grace, and revocation target.
- Database engine, hosting, region, backup, and recovery objectives.
- Signing HSM/KMS provider, ownership, rotation, and emergency procedure.
- Data retention, privacy, account deletion, and support workflow.

## 10. Implementation gates

Do not start production backend implementation until the account/authentication approach, payment provider, approved plan matrix, device policy, privacy requirements, and signing-key ownership are confirmed.

Once approved:
1. Write versioned database migrations and constraints.
2. Implement authentication and account endpoints.
3. Implement subscription state transitions and webhook inbox/outbox.
4. Implement transactional activation and device transfer.
5. Implement isolated signing integration and key rotation.
6. Implement API contract tests with synthetic accounts and fake provider events.
7. Deploy to staging and test failure/retry/replay/revocation paths.
8. Only then schedule real payment and desktop activation tests with explicit approval.
