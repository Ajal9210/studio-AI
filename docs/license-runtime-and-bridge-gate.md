# License activation and Bridge entitlement gate

## Local runtime behavior

- Signed license tokens are stored separately from Premiere pairing credentials.
- The license token store is encrypted with Windows DPAPI for the current Windows
  user and uses an atomic replace. Corrupt or inaccessible data fails closed.
- The installation device ID is a SHA-256 digest derived from the Windows
  MachineGuid. The raw MachineGuid is not written to the license token file.
- GUI Bridge startup checks the saved signed license. If no usable token exists,
  it asks the user to paste one, verifies it, and persists it.
- CLI activation is available as `studio-ai license activate --token-file PATH`.
  Status is available as `studio-ai license status`; the device-bound ID is
  shown by `studio-ai license device-id`.
- CLI and GUI Bridge startup both require an active, current-period entitlement.
  The offline paid grace period does not authorize a new Bridge pairing.
- The Premiere CEP pairing token is not the paid license token. It remains
  cached by CEP until the pairing changes; after renewal the user enters the
  new pairing token once.

## Publisher key provisioning

`licensing.trusted_keys.TRUSTED_LICENSE_PUBLIC_KEYS` is the publisher-controlled
release key map. It is intentionally empty until the production signing public
key is supplied. Never ship a private signing key in Studio AI.

Environment-supplied keys are disabled by default. They are accepted only when
`STUDIO_AI_ALLOW_DEV_LICENSE_KEYS=1` is explicitly set, for synthetic
development only. This is not a production trust configuration.

## Not yet live

- No production public key has been provisioned.
- No server endpoint, payment provider, renewal callback, polling, revocation
  feed, or account activation service is connected.
- The release key rotation and emergency key revocation policy is not finalized.
- Windows MachineGuid/DPAPI runtime and the full GUI/CLI flow are not real-tested.
- Actual Premiere CEP pairing after a real license renewal is not real-tested.

Do not describe subscription renewal as automatic until the trusted release key,
licensing backend, payment lifecycle, and revocation path are connected.
