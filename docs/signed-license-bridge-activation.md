# Signed license to Premiere Bridge activation

## Implemented adapter

`licensing.bridge_activation.activate_bridge_from_signed_token` is the only new
activation path in this phase. It:

1. Verifies the Ed25519 token with the configured `LicenseVerifier`.
2. Checks that the signed device ID matches the current installation.
3. Requires the signed entitlement to be currently active and within its
   explicit issue/expiry window. Offline grace is not accepted as a renewal.
4. Calls `BridgeCredentialStore.activate_verified_license` only after those
   checks, preserving the pairing token for the same license period and
   rotating it for a new signed period.

The adapter is network-independent. A future activation UI/service must obtain
the signed token from the trusted licensing backend and pass the configured
trusted public keys and stable installation device ID. No public key, private
signing key, account secret, or payment endpoint is embedded in this change.

## Not yet live

- No production public-key configuration or key-rotation policy exists.
- No licensing backend, payment callback, renewal polling, activation UI, or
  app-wide entitlement gate is connected.
- GUI and CLI Bridge startup still use the locally persisted pairing token;
  they do not yet require an activated paid entitlement.
- Revocation changes are only known after a fresh signed token is obtained.
- The adapter is covered only by generated Ed25519 test keys and synthetic
  credentials. Windows DPAPI and Premiere CEP behavior remain real-test items.

Do not describe payment renewal as automatic until the backend and app lifecycle
are connected and RT-15 has passed in an explicitly approved real test.
