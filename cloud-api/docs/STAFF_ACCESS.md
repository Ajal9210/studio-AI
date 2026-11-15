# Staff access foundation

## Roles

- `user`: standard account. Default for every email and Google registration.
- `staff`: may read the internal staff API.
- `admin`: may read the same staff API and is reserved for future privileged management operations.

The role is server-controlled. Registration rejects extra fields, including `role`. No public API can promote a user, deactivate accounts, change subscriptions, or assign roles.

## Staff API (read-only)

All endpoints require an active session and a verified account email:

- `GET /api/v1/admin/overview`
- `GET /api/v1/admin/users`
- `GET /api/v1/admin/devices`
- `GET /api/v1/admin/tasks`
- `GET /api/v1/admin/subscriptions`
- `GET /api/v1/admin/audit`

Regular users receive HTTP 403. Missing/expired sessions receive HTTP 401. Staff reads are recorded in `admin_audit_events`.

Task inventory intentionally excludes user prompts, options, and results. The staff API never returns password hashes, session tokens, local media paths, or media bytes.

## Assigning the first staff account

Do not add an automatic bootstrap administrator and do not expose role assignment over the public API. After the user account has been created and its email verified, an operator with direct database access may assign the approved role:

```sql
UPDATE users
SET role = 'staff'
WHERE email = '<verified staff email>'
  AND email_verified_at IS NOT NULL
  AND role = 'user';
```

Check that exactly one row was updated. Use `admin` only for the trusted system owner. Database credentials must remain in the deployment secret store, never in source control or chat.

## Production requirements not yet implemented

- MFA or another second factor for staff accounts.
- Explicit staff permission matrix for future write operations.
- Production migration execution and rollback procedure.
- Real deployment and security review.

The current API is intentionally read-only. The Admin web page is a later phase and is not included in this change.
