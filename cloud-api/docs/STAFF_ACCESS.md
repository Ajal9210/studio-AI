# Studio AI Staff Admin access model

## Roles

- `user`: standard account. Default for every email and Google registration.
- `staff`: internal operator. May access the staff console after email verification.
- `admin`: project owner. Has the same staff-console access plus ownership of deployment, secrets, billing-provider and role-management decisions.

The role is server-controlled. Registration rejects extra fields, including `role`. No public API can promote a user, deactivate accounts, change subscriptions, or assign roles.

## Staff console API (read-only inventory + support triage)

All endpoints require an active session and a verified account email. Staff and owner accounts may read:

- `GET /api/v1/admin/overview`
- `GET /api/v1/admin/users`
- `GET /api/v1/admin/devices`
- `GET /api/v1/admin/tasks`
- `GET /api/v1/admin/subscriptions`
- `GET /api/v1/admin/audit`

Staff may also triage customer support:

- `GET /api/v1/support/conversations`
- `GET /api/v1/support/conversations/{id}/messages`
- `POST /api/v1/support/conversations/{id}/messages`
- `PATCH /api/v1/support/conversations/{id}/status`

Regular users receive HTTP 403 from staff inventory endpoints. Missing/expired sessions receive HTTP 401. Unverified staff/owner accounts receive HTTP 403. Staff reads and support actions are recorded in `admin_audit_events`.

Task inventory intentionally excludes user prompts, options, and results. The Staff API never returns password hashes, session tokens, local media paths, or media bytes.

## Privilege boundaries

Staff console is deliberately operational and mostly read-only. Staff cannot:

- assign or change roles;
- deactivate or delete accounts;
- change subscriptions, plan entitlements or payment state;
- view or edit provider secrets;
- trigger paid AI requests or purchases;
- access original customer media or local file paths;
- issue remote desktop commands or control Premiere sessions.

These actions require a separately authorized owner workflow and explicit audit controls.

## Assigning staff

Do not add an automatic bootstrap administrator and do not expose role assignment over the public API. After an account has been created and its email verified, an operator with direct database access may assign the `staff` role:

```sql
UPDATE users
SET role = 'staff'
WHERE email = '<verified staff email>'
  AND email_verified_at IS NOT NULL
  AND role = 'user';
```

Check that exactly one row was updated. Database credentials must remain in the deployment secret store, never in source control or chat.

## Production requirements not yet implemented

- MFA or another second factor for staff and owner accounts.
- Granular staff permission matrix for future write operations.
- Production migration execution and rollback procedure.
- Real deployment and independent security review.
