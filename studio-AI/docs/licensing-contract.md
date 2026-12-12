# AI Editor licensing contract

## Plans
- Trial: exactly three days, one claim per authenticated account.
- Monthly and yearly ($19/year base) paid subscriptions: expiry and AI credit carry-over supplied by the verified billing adapter.

## Activation keys
Each paid subscription receives a unique random activation key. The server
stores only its SHA-256 hash. The plaintext is shown once when the subscription
is issued. Activation requires the same authenticated account to which the
subscription was assigned.

A key copied to another account is rejected. A second device is rejected when
all configured device seats are occupied. Device-seat limits are set per
subscription by the admin service, not hard-coded into the desktop client.
The backend service currently supports 1 to 10 configurable seats. Admins can
rotate a lost or exposed activation key; rotation invalidates the previous key.

The current subscription registry is a service layer, not a deployed public API.
The HTTP layer must authenticate users before activation and authorize staff
before creating, listing, deactivating or revoking subscriptions.

## Feature entitlements and add-on licenses

After activating a paid base subscription, the user is shown the full eligible
activity catalogue and independently chooses any three activities they need.
There is no fixed, preselected or mandatory bundle of three activities. The
selection UI must show all eligible items, descriptions, locked items, and the
number of occupied and remaining slots. Users can revisit the selection screen
and replace their choices at any time, with confirmation if a change affects
features currently used by a project.

The base subscription grants three simultaneous activity slots. Each separately
purchased add-on license grants three additional slots. A maximum of three
add-ons may be attached to one base subscription, for a maximum capacity of
twelve simultaneous activities. Add-ons are bound to the same authenticated
account and base subscription; they are not standalone licenses.

The user may select any combination from the versioned capability catalogue
within their available slot count. Stable capability IDs, never translated UI
labels, are used in signed claims. The server is authoritative for add-on issue,
activation, expiry, revocation, account binding and capacity. The desktop must
not grant capabilities based only on a local setting. Subtitle capabilities
follow the same selection and slot rules when listed as separate catalogue items.

If the base subscription expires or is revoked, add-ons cannot independently
authorize new work. Existing projects and exported files remain accessible and
must never be deleted, hidden or modified because of an entitlement change.
A project records the capability IDs it uses; if a user later deselects one,
the app explains which functions are unavailable and preserves the project data.
## Offline policy
A valid signed entitlement permits project work and exports on its bound device
while the current time is before the signed expiry. Monthly and yearly paid
entitlements receive a three-day offline-only grace period after expiry. This
grace is not available when the client is online and the server confirms expiry.
The three-day trial remains exactly three days and receives no grace extension.
Revocation or payment changes made while offline are learned at the next
successful server sync.

Offline enforcement on a general-purpose PC cannot fully trust the system clock.
Production hardening must persist last trusted server time in OS-protected
storage and reconcile it on reconnect. Never claim that a locally stored token
alone prevents clock rollback or hardware cloning.

## Signed entitlement
The server signs canonical JSON claims using Ed25519. The desktop contains only
public keys. The private signing key remains on the server. Claims bind the
license ID, account, device, plan and validity period.

No media paths, photos, video, audio, project files or edit metadata are sent
to the licensing service.

## Expiry behavior
Existing projects and exported files remain accessible after expiry. New
automated jobs and exports require a valid entitlement. Subscription expiry
must never delete or hide user work.

## Deployment not yet complete
Account login, email verification, password reset, public HTTPS API, payment
webhooks, staff authentication, production database operations and deployment
are not yet connected.
