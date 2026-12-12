"""Publisher-controlled Ed25519 public keys for production license verification.

The release build must populate this mapping with public keys only. Never put
private signing keys in this repository or desktop application.
"""

TRUSTED_LICENSE_PUBLIC_KEYS: dict[str, str] = {}
