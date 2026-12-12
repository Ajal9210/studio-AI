# AI Editor updater contract

Release metadata is accepted only when signed with a trusted Ed25519 key.
Each component has a numeric version, HTTPS URL, expected byte length and
SHA-256 digest.

Downloads are written to a dedicated staging directory outside source-media
and user-project roots. A package is accepted only after its size and digest
match the signed manifest. Failed partial downloads are removed.

## Installation boundary

The future installer may update only files owned by AI Editor inside its own
application installation directory. It must not recursively scan and clean
user folders. It must never delete, rename, move, or overwrite:
- original photos, videos or audio;
- user project folders or Premiere projects;
- exported videos and rendered outputs;
- user presets, custom profiles or configuration;
- any unrelated files outside the application-owned installation directory.

The updater must preserve user configuration and project data. It must stage
the new application version separately, verify all files, back up the previous
application version, and then switch versions using a recoverable operation.
If installation fails, it must restore the previous application version.
Rollback applies only to AI Editor-owned program files, never user content.

The current implementation only verifies signed manifests and stages
hash-verified packages. It does not install, execute, delete, extract or replace
anything. Update notifications, installation and rollback remain release gates.

No user media or project data is uploaded during update checks.
