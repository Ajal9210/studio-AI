# Premiere Bridge persistent pairing and license-period rotation

## User-visible behavior

- The local Bridge pairing token is generated once and persisted across Studio AI restarts.
- On Windows it is encrypted with DPAPI for the current Windows user at `%LOCALAPPDATA%/StudioAI/Security/premiere-bridge.bin`.
- After the user enters the token and successfully connects once, the Premiere CEP panel saves it in its own local storage and reconnects automatically when the panel opens.
- Disconnect only ends the current connection. It does not erase the saved pairing.
- **Forget saved pairing** clears the token from this Premiere installation.
- If the Bridge rejects the saved token with HTTP 401, the panel clears the stale token and asks for the new period token once.

## Keep the two token types separate

1. **License entitlement token**: signed by the licensing service, has a license ID, device ID, plan, issue time and expiry time. It is verified by `LicenseVerifier`.
2. **Bridge pairing token**: a random local bearer credential used only for the loopback Premiere Bridge. It is DPAPI-protected by Studio AI and cached by the CEP panel for convenient reconnection.

The license entitlement token is never placed in Premiere local storage. The Bridge pairing token is not proof of payment and must never bypass license verification.

## Billing-period rotation contract

`BridgeCredentialStore.activate_verified_license(claims)` rotates the Bridge pairing token only when the verified license ID or signed billing period changes. The billing period identity is derived from the signed `issued_at` and `expires_at` values. Re-processing the same signed period returns the same pairing token. A new billing period creates a new token, so the previous token receives HTTP 401 after the Bridge restarts with the new credential.

The caller must pass a `LicenseClaims` object obtained from the trusted `LicenseVerifier`. Do not construct claims from user-entered text or unsigned server responses.

## Current implementation boundary

Implemented:
- DPAPI-backed local credential persistence and atomic file replacement.
- Stable Bridge token across app restarts.
- CEP token persistence, startup auto-connect, explicit forget control and stale-token clearing.
- A rotation API driven by verified license claims, with synthetic tests for same-period stability and new-period rotation.

Not yet wired:
- The existing `LicenseVerifier` is a verification foundation, but there is not yet a production public-key configuration, activation UI, billing service connection, or app-wide entitlement lifecycle.
- Consequently, automatic rotation on an actual payment renewal is **not live yet**. The licensing activation/renewal flow must call `activate_verified_license` after signature, device and entitlement checks, before starting the Bridge.
- The app must also evaluate expiry/revocation using the licensing policy before enabling Bridge-dependent actions. The pairing token alone never grants paid features.

## Security and real-test boundary

- DPAPI encryption and recovery under the intended Windows user must be verified on a real Windows installation.
- CEP local storage is scoped to the Premiere extension profile but is not DPAPI-encrypted. It is a local convenience cache, not a substitute for Windows account security. A future native secure-storage adapter can remove this plaintext cache if the threat model requires it.
- No real Premiere test, license activation, billing request, CEP installation, or user project operation was performed during this implementation.
