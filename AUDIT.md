# Audit and upgrade notes

## Verification status — read this first

| Area | Status |
|---|---|
| Face engine, policy, IP handling, surge analytics (47 tests) | **Run and passing** |
| Every Python file | Compiles; no undefined names (ruff) |
| Django app (views, serializers, consumers, signals, settings, template) | **Not executed.** Django was not installable in the environment this was done in |
| `core/tests/test_api_security.py` | Written, **never run** |

Before relying on any of this, run `python manage.py check`, `migrate`, and
`python manage.py test core`. Expect to fix small things.

**Migrations `core/0003` and `core/0004` were written by hand** (Django could
not run here). A script confirmed they declare exactly the fields and alert
categories the model does, but also run `python manage.py makemigrations --check`:
it should report no changes.

## What was wrong

The project was a half-finished refactor. Newer modules (`policy`, `audit`,
`net`, `auth_backends`, `throttles`, `audit_views`, `surge_service`) and a test
suite had been added, but nothing called them, and the tests described a face
engine the code did not have.

### Critical

| # | Problem | Fix |
|---|---|---|
| 1 | `/api/face/detect/` and `/api/face/match/` were `AllowAny`. Anyone on the network could run face searches, and match results returned full Ghana Card PINs | Role-restricted, throttled, purpose required, masked PINs |
| 2 | The dashboard needed no login and showed wanted persons and security events | Login required; each panel gated by role (server and template) |
| 3 | Face "matching" compared raw-pixel cosine similarity to random vectors. Such vectors score about 0.75 against everything, so with a 0.75 default threshold results were noise | Pearson correlation on a normalised thumbnail; unrelated faces now score near 0 |
| 4 | Secret key, DB password and `DEBUG=True` hard-coded | Environment-driven; app refuses to start in production without a secret |
| 5 | WebSocket feed unauthenticated, everyone got every alert, any client could broadcast fake alerts | Authenticated, per-role category filtering, replay filtered, injection limited to System_Admin demo mode, Origin validation |
| 6 | Ghana Card PINs exposed to fire/disaster staff through the nested incident serializer, and to anyone via vehicle owner data | Masked everywhere except the audited lookup |

### Functional bugs

- Flagging an **existing** person/vehicle as wanted/stolen never raised an alert (handlers only fired on create). Now compares previous state and fires after commit.
- Seed data: `reported_at` is `auto_now_add`, so every seeded incident was stamped "now". That would make the surge analytics flag every region. Seed now backdates properly and tolerates random ID collisions.
- Seed command suppressed alerts via an env var read at import, before the command could set it. Now read at call time.
- `[IsA() | IsB()]` in views: DRF's `|` is defined on permission classes, not instances, so this should raise `TypeError`. Replaced with role-set permissions.
- `core/tests.py` beside `core/tests/` (and the same in `incidents`) breaks test discovery. Removed.
- `IncidentConsumer` replayed all alert categories, not just incidents.
- `X-Forwarded-For` was trusted blindly in three places, letting a caller forge the IP in the audit trail. Now one helper that honours `TRUSTED_PROXY_COUNT`.
- Audit lines could be forged by typing ` | user=someone` into a username. Fields are now cleaned individually.
- Failed-login brute-force protection was commented out. Replaced with a working lockout.
- Access-denied events could flood the alert table; alerts are now throttled per IP and path.
- Face upload: no pixel-bomb protection (a tiny PNG header declaring a billion-pixel image). Header is checked before decoding; large images are downscaled for detection.
- `setup_demo_users` shipped fixed passwords, including a superuser. Now random, shown once, and refuses to run with `DEBUG` off.
- `DEMO_SCRIPT.md` claimed a "tamper-evident" log, "zero external dependencies" and no matching capability. Corrected.

### Wired in (existing code that nothing used)

Lockout backend, throttles, `/api/audit/` for the Oversight role, and
`/api/incidents/surges/` (explainable z-score anomaly detection).

## Still open

1. **Audit sealing needs operating discipline.** The chain (see below) only protects what has been sealed, so `seal_audit_trail` must run on a schedule, `AUDIT_SEAL_KEY` must be set, and the newest hash must be copied somewhere the application cannot write.
2. **WebSocket sessions** are authenticated at connect only and are not closed on logout.
3. **No MFA** for officers; no per-role IP allow-listing.
4. **Flag approval is enforced by the application, not the database.** Anyone with direct database or shell access can still change a flag; the platform now *detects* that (`UnapprovedFlagChange`, critical alert, `report_unbacked_flags`) but cannot prevent it. Existing flags, including all seed data, have no approval behind them and show up as "unbacked" until re-requested.
5. `Incident.region` has no DB-level choices (validated in the serializer only; adding choices needs a migration).
6. Face matching loads every embedding per request. Fine for hundreds, not for millions (needs a vector index).
7. Leaflet and map tiles come from public CDNs. Vendor them for an air-gapped deployment.
8. No Dockerfile, CI, or pinned requirements.
9. Persons are writable by Police. Whether police should edit identity records at all is a policy question for the pilot.

## Added since the first audit

| Feature | Where | Notes |
|---|---|---|
| **Tamper-evident audit trail** | `core/audit_chain.py`, `core/audit_seals.py`, commands `seal_audit_trail` / `verify_audit_trail`, `GET /api/audit/verify/` | Hash-chained (HMAC with a key) blocks in an append-only file. Detects edited, deleted, inserted or reordered entries and tampered seal records. Truncating the file is only caught against an externally recorded hash. Seals entries older than 60 s so late-committing transactions cannot cause false alarms |
| **Incident triage** | `incidents/triage.py`, `POST /api/incidents/triage/` | Explainable rule engine: suggests type, severity, region and lists likely duplicate reports from the last 6 hours. English and Pidgin, plus a small Twi/Ewe/Hausa starter lexicon. Returns no suggestion rather than guessing. Report text is never written to the audit trail |

Both have pure-Python unit tests that were run (25 and 13 cases). Their Django
endpoints and commands have integration tests that were not run.

**Triage limits.** The local-language terms are a starter list from general
knowledge and need review by native speakers. Nothing here was tuned or
validated on real reports. Treat accuracy as unknown until it is measured on
real, consented, anonymised data.

### Approval controls on wanted/stolen flags

| Piece | Where |
|---|---|
| Rules (reason, authority reference, review date, four-eyes, lapse) | `core/flag_rules.py` (pure, 13 tests run) |
| Workflow, atomic and row-locked | `core/flag_service.py` |
| API | `POST/GET /api/flag-requests/`, `{id}/approve|reject|cancel/`, `unbacked/` |
| New role | `Police_Supervisor` (data migration `core/0003`); **System_Admin and superusers cannot approve**, deliberately |
| Model | `FlagRequest` (`core/0004`); never deleted, so the history stays complete |
| Bypass closed | `is_wanted` / `is_stolen` are read-only in the person/vehicle API and the admin |
| Bypass detected | Any flag change outside the workflow is audited and raised as a critical security alert |
| Lapse | `python manage.py lapse_flags` (cron): flags clear on their review date unless renewed (90 days person/wanted, 180 days stolen) |
| Reconcile | `python manage.py report_unbacked_flags`, `GET /api/flag-requests/unbacked/` |

Officers see only their own requests; supervisors, NSB, Oversight and admins see all.
Oversight sees masked PINs and no names.

### Dispatch recommendations

`GET /api/incidents/{id}/dispatch/` and `GET /api/incidents/dispatch_preview/`
(`incidents/dispatch.py`, 18 tests run). Recommends the nearest police, fire and
ambulance units by incident type and severity, with the number to send and a
rough ETA.

**Everything numeric here is a placeholder.** The unit registry is synthetic
(regional and district capitals, not real stations), distance is straight-line
x 1.4 at a flat speed with no road network or traffic, and availability is
unknown. It is advisory only and sends nothing to anyone. Real value needs the
real station registry and, ideally, live vehicle locations (AVL).

## Roadmap: making it genuinely strong

**Before any pilot with real data.** Complete the open items above (schedule and monitor the audit seal, with the newest hash copied off-box); file a Data Protection Impact Assessment with the Data Protection Commission (Act 843 treats biometrics as special personal data); third-party penetration test.

**Biometrics, done responsibly.** The current "embedding" is a thumbnail, not recognition. Replace `FaceDetectionService.embed_image` with a trained model (an ArcFace-class network, or NIA's IVSP) behind the same interface, add liveness detection, and build an evaluation harness that reports false-match and false-non-match rates at the operating threshold **broken down by demographic group**. Published NIST evaluations have found some algorithms produce markedly more false matches on West African faces, so this must be measured on Ghanaian data before deployment, and no match should ever trigger action without human verification.

**Operational AI with strong value and lower risk:**
- Replace the rule-based triage with a trained multilingual classifier (same `triage()` interface), fed from SMS/USSD and 112 call transcripts, with Ga added to the lexicon and native-speaker review.
- Spatial analytics on PostGIS: space-time hotspots, resource pre-positioning and nearest-unit dispatch recommendations (the surge score already provides an explainable baseline).
- Number-plate recognition for the Ghana format feeding the stolen-vehicle alerts.
- Link analysis across incidents, vehicles and persons, with oversight review of every query.
- Real station registry and live unit availability/location for dispatch, then routing on the actual road network.
- Adapters for 112 CAD, GNFS AFCAS, NIA IVSP and DVLA VEDIS.
- Offline-first mobile/PWA for field officers.
- Model registry: every AI output records model version, inputs, score and known limits, so oversight can audit decisions and not just queries.
