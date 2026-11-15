# Studio AI subscription plan and feature matrix

Status: Draft 1. Product-owner decisions required. This document does not activate or enforce plan restrictions.

## 1. Guardrails

- Studio AI is one universal AI production assistant with multiple creative profiles, not a wedding-only editor.
- Opening existing projects and read-only inspection must remain available even if a subscription expires.
- Original photos, videos, audio, camera files, and Premiere projects remain read-only. Licensing must never alter or remove user files.
- Do not add entitlement gates to existing job, export, or Bridge paths until the product owner approves the exact matrix.
- A server response or payment-provider event is not trusted by the desktop unless the server validates it and issues a trusted signed entitlement.
- Pricing, currencies, taxes, quotas, device limits, and payment provider are intentionally unspecified.

## 2. Current implementation facts (not product decisions)

| Item | Current code/document fact | Product status |
|---|---|---|
| License plan identifiers | `trial`, `monthly`, `yearly` | Implemented identifiers only |
| Trial duration | Verifier currently expects 5 days | Must be approved before production |
| Paid offline grace | Verifier currently allows 3 days | Must be approved before production |
| Free local tier | No defined free entitlement tier found in current claims | Undecided |
| Feature-level claims | Current `LicenseClaims` has no feature list | Not implemented |
| Production publisher keys | Trusted public-key map is empty | Not configured |
| Licensing backend/payment | No live server or payment provider | Not connected |
| Project opening | License decision defaults `can_open_projects=True` | Preserve as safety baseline |
| Bridge pairing | Requires verified signed entitlement in the current adapter | Local implementation only; no live activation service |

## 3. Candidate feature dimensions

These are capability dimensions to decide, not a promise that every capability is already production-ready.

| Capability key (proposed) | Meaning | Safety / product note |
|---|---|---|
| `project.open` | Open existing Studio AI projects | Keep available without an active paid entitlement |
| `project.inspect` | Read-only project inspection and recovery | Keep available without an active paid entitlement |
| `ai.jobs.start` | Start AI analysis and creative-planning jobs | Decide whether trial/free/paid |
| `ai.profiles.all` | Access all eight creative profiles | Decide whether any profile is limited |
| `ai.models.premium` | Use premium hosted AI models | Requires provider, privacy, and usage-cost policy |
| `sync.multicam` | Run supported 2–3 camera sync analysis | Must disclose confidence and manual-review limits |
| `render.local` | Run local render/export workflow | Decide whether free, quota-based, or paid |
| `render.premium` | Use premium render/encode features, if implemented | Do not imply unsupported capabilities |
| `bridge.premiere` | Pair and hand off approved packages to Premiere | Import remains user-confirmed |
| `jobs.batch` | Run multiple jobs in a batch | Define concurrency and queue limits |
| `cloud.tasks` | Use cloud task dispatch | Define privacy, region, retention, and usage limits |
| `storage.cloud` | Store project assets or results in cloud | Not assumed to exist |
| `support.priority` | Priority support entitlement | Define an actual support process first |

## 4. Plan matrix (all undecided cells require approval)

| Capability / policy | Free local | 5-day trial candidate | Monthly | Yearly |
|---|---|---|---|---|
| Open existing projects | Preserve | Preserve | Preserve | Preserve |
| Read-only inspection | Preserve | Preserve | Preserve | Preserve |
| Start AI jobs | TBD | TBD | TBD | TBD |
| Eight creative profiles | TBD | TBD | TBD | TBD |
| Premium hosted models | TBD | TBD | TBD | TBD |
| Multicam sync | TBD | TBD | TBD | TBD |
| Local render/export | TBD | TBD | TBD | TBD |
| Premiere Bridge | TBD | TBD | TBD | TBD |
| Batch jobs | TBD | TBD | TBD | TBD |
| Cloud task dispatch | TBD | TBD | TBD | TBD |
| Cloud storage | TBD | TBD | TBD | TBD |
| Priority support | TBD | TBD | TBD | TBD |
| Concurrent devices | TBD | TBD | TBD | TBD |
| Offline grace | TBD | Current code: 5-day trial has its own expiry; paid grace is currently 3 days | TBD | TBD |

No feature should be treated as included or excluded until the TBD cells are approved. In particular, do not infer that yearly must have more features than monthly; a discount, longer term, or different quota is a product decision.

## 5. Quotas and commercial policy to decide

| Decision | Required definition | Current status |
|---|---|---|
| Free tier | Whether it exists; local-only scope; any watermark or quota | Open |
| Trial | Eligibility, duration, one-time/repeat policy, included capabilities | Code currently uses 5 days; policy unapproved |
| Monthly plan | Price, currency, renewal date, cancellation, refund rules | Open |
| Yearly plan | Price, currency, renewal date, cancellation, refund rules | Open |
| AI usage | Credits, job count, duration, model cost ceiling, overage behavior | Open |
| Rendering | Export count, resolution, duration, queue/concurrency | Open |
| Cloud | Storage, bandwidth, retention, region, deletion and export | Open |
| Devices | Concurrent device count, transfer cooldown, lost-device recovery | Open |
| Offline use | Token lifetime, refresh cadence, grace, revocation delay | Code currently has 3-day paid grace; policy unapproved |
| Payments | Provider, webhook signature validation, taxes, chargebacks | Open |
| Privacy/support | Data retention, account deletion, support/recovery process | Open |

## 6. Entitlement contract proposal

Prefer explicit capability claims over scattered plan-name checks. Example shape for a future signed token (illustrative only):

```json
{
  "schema": "studio-ai-license/2",
  "plan": "monthly",
  "features": {
    "project.open": true,
    "project.inspect": true,
    "ai.jobs.start": false,
    "sync.multicam": false,
    "bridge.premiere": false
  },
  "limits": {
    "active_devices": null,
    "monthly_ai_credits": null,
    "max_concurrent_jobs": null
  }
}
```

The server must be authoritative for subscription state and limits. The desktop verifies the signature, device binding, token period, schema, and known critical claims. Unknown critical claims fail closed. Do not store card/payment data in the desktop app. Keep the signing private key server-side.

## 7. Approval checklist

- [ ] Confirm whether a Free local tier exists.
- [ ] Approve the exact five-day trial policy or change it.
- [ ] Approve the monthly and yearly capability rows.
- [ ] Define AI credits, job limits, render limits, and concurrency.
- [ ] Define concurrent devices and transfer/recovery rules.
- [ ] Approve token lifetime, refresh cadence, offline grace, and revocation target.
- [ ] Choose payment provider and supported currency/countries.
- [ ] Approve privacy, retention, account deletion, refunds, and support flows.
- [ ] Approve which job entry points enforce each capability.

## 8. Safe implementation order after approval

1. Finalize the matrix and stable capability keys.
2. Version the signed license claim schema and server API contract.
3. Implement server persistence, authentication, subscription state, and idempotent payment webhooks.
4. Implement server-side signing and trusted public-key rotation/revocation.
5. Add desktop capability checks only at approved job boundaries.
6. Keep project open/read-only inspection independent from paid job entitlements.
7. Add synthetic contract tests and staging tests before any real billing or production activation.

## 9. Current recommendation

Do not enable plan-based blocking yet. First approve the matrix and commercial rules. Until then, retain the existing fail-closed signed-license requirement for protected Bridge pairing, keep project viewing/read-only behavior available, and do not introduce arbitrary export or AI-job restrictions.
