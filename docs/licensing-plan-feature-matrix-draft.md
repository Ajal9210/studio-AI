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

## 4. Product-owner-approved four-tier structure

The product owner has approved the following four customer-facing creative packages. These package choices are separate from billing duration (monthly/yearly) and do not themselves activate a signed entitlement.

| Package code | Customer offer | Scope | Product status |
|---|---|---|---|
| `automatic_montage` | Automatic Montage | Project setup, original media folder selection, local metadata analysis, automatic montage planning and available timeline preparation | Core workflow partially available; final render/review remains explicit |
| `advertising_montage` | Advertising Montage | Advertising, product and brand creative direction, commercial edit templates and relevant output workflows | In development; only modules marked available may be advertised as working |
| `studio_full` | Studio Full | All Studio AI creative modules, once each module is released and verified | Future/full package; must not imply unfinished modules are currently usable |
| `custom_selection` | Custom Selection | Customer chooses individual modules; Studio AI calculates a custom quote from that selection | Selection UI exists; quote approval and billing activation are not connected |

### Feature availability display

Each feature must expose two independent states:

1. **License selection:** selected or not selected for the account.
2. **Implementation status:** working, partially working, or in development.

Desktop and website must show both states. A selected feature that is still in development must display **Jarayonda**, not **Ishlaydi**. An unselected feature must display **Litsenziyada tanlanmagan**. Project opening and read-only project inspection remain available independently of paid creative features.

| Feature key | Current implementation assessment | UI status |
|---|---|---|
| `media_analyzer` | Automatic media folder indexing and pinned FFprobe metadata collection | Working |
| `scene_intelligence` | Scene-detection foundation; semantic creative selection is incomplete | Partially working |
| `synchronization` | Multicam synchronization not yet verified end-to-end | In development |
| `quality_control` | Technical quality checks exist; full automated creative QC is incomplete | Partially working |
| `creative_director` | Automated creative direction is not complete | In development |
| `editing_engine` | Timeline/sequence preparation exists; full automatic finished-video editing is incomplete | Partially working |
| `motion_engine` | Motion design automation not complete | In development |
| `audio_engine` | Audio analysis exists; full automated mixing/mastering is incomplete | Partially working |
| `text_engine` | Automated titles/subtitle generation not complete | In development |
| `quality_inspector` | Some export/preview checks exist; complete final quality inspection is incomplete | Partially working |

### Commercial and activation rules

- No numeric price has been approved for packages 1–3. Do not invent or publish amounts.
- Package 4 is quoted from the selected feature set and requires an administrator-approved price.
- The website may display the four package choices and carry the selected package into account registration, but must label the request as pending until a quote and signed license are issued.
- Billing duration (trial/monthly/yearly), currency, taxes, quotas and device limits remain separate commercial settings.
- The desktop may display selected modules from the authenticated Cloud license catalog, but feature enforcement must ultimately use signed, server-issued capability claims. A client-side selection alone is not an entitlement.
- No payment provider or production signing key is currently connected. Do not treat a saved feature selection as paid activation.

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
- [x] Approve the four customer-facing creative package structure: automatic montage, advertising montage, Studio Full, and custom selection.
- [ ] Set numeric prices for packages 1–3 and define the quote approval process for package 4.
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
