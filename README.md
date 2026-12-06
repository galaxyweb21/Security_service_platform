# Ghana Security Services Platform (prototype)

An integrated intelligence layer for Ghana's security services: shared incident
awareness for Police, GNFS and NADMO; controlled identity and vehicle lookups
(NIA / DVLA simulation); explainable surge detection; real-time alerts; and an
independent audit trail for oversight. **Synthetic data only.**

See `AUDIT.md` for what was fixed in this version and the roadmap.
`DEMO_SCRIPT.md` is the stakeholder walkthrough and pilot proposal.

## Run it locally

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

export DJANGO_DEBUG=1 ALLOW_DEMO_ALERTS=1   # local demo only
python manage.py migrate
python manage.py seed_demo_data
python manage.py setup_demo_users        # prints a random password per role, once
# After pulling this version: python manage.py makemigrations --check   (should say no changes)
python manage.py runserver               # Daphne serves HTTP + WebSocket
```

Sign in at `/api-auth/login/`, then open `/dashboard/`.

Production needs `DJANGO_SECRET_KEY` (the app refuses to start without it),
PostgreSQL, `REDIS_URL`, and HTTPS. See `.env.example`.

## Roles

Every access rule lives in one file: `core/policy.py`. DRF permissions
(`core/permissions.py`), the dashboard and the WebSocket feed all read from it.

| Role | Can do |
|---|---|
| Police | Person records, wanted lists, vehicles, incidents (read/write), face detect + match, **request** flags |
| Police_Supervisor | **Approve/reject** flag requests (never their own); wanted/stolen lists, incidents, dashboard. No face tools |
| GNFS | Incidents (read/write), dashboard |
| NADMO | Incidents (read), dashboard |
| NIA_Operator | Ghana Card PIN lookup only |
| DVLA_Operator | Vehicle records and lookups, stolen list |
| NSB_Analyst | Read incidents, wanted/stolen lists, face detect + match |
| Oversight | Read-only audit trail (`/api/audit/`), dashboard |
| System_Admin | Everything except approving flags, plus demo alerts when enabled |

## Safeguards

- Sign-in required everywhere; per-(username, IP) login lockout; 8-hour sessions.
- Face matching needs a stated purpose, is rate-limited, cannot use a threshold
  below the configured floor, and returns masked Ghana Card PINs.
- Every lookup is audited with a masked PIN and a hash, never the full number.
  Reading the audit trail is itself audited.
- The audit trail is tamper-evident once sealed: `seal_audit_trail` chains entries
  into hashed blocks, `verify_audit_trail` (or `GET /api/audit/verify/`) detects
  edits and deletions. Schedule the seal command and set `AUDIT_SEAL_KEY`.
- Live alerts are filtered per role on the WebSocket; clients cannot inject alerts.
- Face images are never stored; only a SHA-256 hash is logged.
- Wanted/stolen flags change only through a two-person approval (below); any other
  change is logged and raised as a critical alert.

## Operations

```bash
python manage.py seal_audit_trail      # every few minutes (cron); record the printed hash off-box
python manage.py verify_audit_trail    # exits non-zero on tampering; add to monitoring
python manage.py prune_alert_events    # trim the live-alert replay table
python manage.py lapse_flags           # hourly (cron): clear flags past their review date
python manage.py report_unbacked_flags # flags with no approval behind them; non-zero if any
```

## Wanted / stolen flag approvals

An officer asks (`POST /api/flag-requests/`) with a reason, a case/warrant
reference and a review date. A different `Police_Supervisor` approves or rejects
it; only then does the flag change. Nobody approves their own request, and
System_Admin and superusers cannot approve at all. Flags lapse on their review
date unless renewed; clearing a flag takes the same two steps.

Flags set before this workflow (including demo seed data) have no approval behind
them and are listed by `report_unbacked_flags` until re-requested.

## Dispatch recommendations

`GET /api/incidents/{id}/dispatch/` (or `dispatch_preview/?type=&lat=&lon=`)
suggests the nearest police, fire and ambulance units and how many to send. The
unit registry is **synthetic** and ETAs are rough, so treat it as a working
prototype of the logic, not an operational tool.

## Incident triage

`POST /api/incidents/triage/` with `{"text": "..."}` (Police, GNFS, System_Admin)
returns a suggested type, severity and region, the words behind the suggestion,
and likely duplicate reports. It is advice for a dispatcher, never an automatic
classification. Local-language terms are a starter list pending native-speaker review.

## Tests

```bash
# Pure Python (needs only numpy + opencv): policy, IP handling, face engine, audit chain, surge analytics, triage
python -m pytest core/tests/test_policy_and_net.py core/tests/test_face_scoring.py \
                 core/tests/test_face_engine.py core/tests/test_audit_chain.py \
                 core/tests/test_flag_rules.py incidents/tests

# Django integration tests (access control, audit, alerts, lockout)
DJANGO_DEBUG=1 python manage.py test core
```

## Notes on django-auditlog versions

`LogEntry` stores its free-text column differently across django-auditlog releases
(`changes_text`, a JSON-text `changes`, or a JSON `changes`). `core/auditlog_compat.py`
detects which one is installed and is the only place that names the column, so audit
writes, the dashboard, the admin, the API and the seal chain work on any of them.

## Database

PostgreSQL only. Put `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` in `.env`
(there is no default password in `settings.py`). The test runner needs a role that may
create databases.

## Supervisor approval panel

Users with the `Police_Supervisor` role see a **Flag Approvals** panel on the dashboard. It lists pending
wanted/stolen flag requests with the reason, authority reference and review date, and lets the supervisor
approve or reject with a note. It uses the same `/api/flag-requests/` endpoints, so the server still enforces
four-eyes (no self-approval, no admin bypass); the panel only hides what the user cannot do anyway.

## Docker and CI

`docker compose up --build` starts PostgreSQL, Redis and the app (set `POSTGRES_PASSWORD` first); it runs in
debug/demo mode. `.github/workflows/ci.yml` runs the migration check, the pure tests and `manage.py test core`
against PostgreSQL on Python 3.8 and 3.11. Once you have a tested build, run `pip freeze` in your venv and pin
`requirements.txt` to those versions.

## Station and unit registry

Dispatch recommendations use a real registry of response units (`incidents.ResponseUnit`).

- Load stations from a CSV (`code,agency,name,region,latitude,longitude`): `python manage.py load_units --csv stations.csv`.
  The file is validated first; one bad row loads nothing. `python manage.py load_units --synthetic` loads demo placeholders.
- Units are also editable in the Django admin (admins only).
- `GET /api/units/` lists active units (roles that read incidents). `POST /api/units/{id}/status/` sets
  AVAILABLE / BUSY / OFFLINE, allowed only to the owning agency (Police and Supervisor for police units, GNFS for fire
  units) and System_Admin. Each change is audited.
- Recommendations skip busy/offline units and say so in the warnings. With an empty registry the engine falls back to
  the synthetic placeholders and labels them as such. Availability is only as fresh as the last status update.

## Map

Markers can be filtered to All / Unresolved / Critical and show full region names. The dashboard map needs no account, key or payment. Basemaps are listed in `core/map_providers.py` and can be switched
from the layer control on the map (the choice is remembered in the browser):

| Basemap | Notes |
|---|---|
| Dark gray (Esri) | default; matches the dashboard theme |
| Streets (Esri), Satellite (Esri) | free with attribution |
| Terrain (OpenTopoMap) | free, fair-use |
| No map (offline outline) | needs no network; schematic outline of Ghana, not survey data |

If a provider delivers no tiles after several failures, the map moves to the next one and finally to the offline
outline, so the incident markers and unit layer always draw. All providers have fair-use terms: for production, self-host
tiles (an OpenStreetMap extract for Ghana with any open tile server) and set `MAP_TILE_URL`. Settings:
`MAP_DEFAULT_BASEMAP`, `MAP_TILE_URL`, `MAP_TILE_SUBDOMAINS`, `MAP_TILE_ATTRIBUTION`.
(CARTO's public basemaps are not used: they now return "API KEY REQUIRED" watermarks. OpenStreetMap's own tile server is not used: it returns "403 Access blocked" to applications outside its usage policy.)

### Ghana-only view, regions, towns and cities

The dashboard map shows **only Ghana**: everything outside the border is covered by a solid mask in the map's own
background colour, so neighbouring countries never appear, whichever basemap is chosen. The map frame is given Ghana's
own shape (from the real boundary), and the view is fitted to it exactly, so the country fills the full width and
height. It cannot be dragged or zoomed out past Ghana.

- **Default view: Esri street map, masked to Ghana** (`MAP_DEFAULT_BASEMAP=esri-street`): streets and roads appear as you
  zoom in, with the regions shaded lightly on top. "Ghana regions only (no map tiles)" needs no provider or network
  (`MAP_DEFAULT_BASEMAP=none`), and Esri dark/satellite and OpenTopoMap are in the layer control, all masked to Ghana.
- **Live incidents** - every unresolved incident that has an exact position, as a coloured marker (red critical, orange
  high, yellow medium, blue low; letter = type; critical/high pulse). Click for details, or use *Jump to an incident* to
  zoom to street level. Incidents without coordinates are counted by region only, and the map says how many.
  Shown to roles that can read incidents (up to the latest 300).
- **Regions** - the 16 regions as filled shapes **shaded by incident count** (same colours as the legend, following
  the All / Unresolved / Critical buttons), with names and counts; hover or click for the numbers. If the region file
  is missing, the earlier bubble view is used.
- **Towns & cities** - built in (`core/places.py`, about 60 places, positions approximate). Regional capitals and the
  largest cities show from the start; other towns appear when you zoom in.
- **Place names (Esri)** - optional extra labels over a tile basemap (off by default).

Accurate boundary data (gold border, region shapes, the Ghana-only mask) is installed once:

    python manage.py fetch_ghana_boundary
    python manage.py fetch_ghana_boundary --file GHA-ADM0.geojson --regions-file GHA-ADM1.geojson   # offline

Data is geoBoundaries (CC BY 4.0, www.geoboundaries.org): `GHA/ADM0` simplified for the country, `GHA/ADM1`
simplified for the 16 regions. Files are validated and saved to `core/static/core/`. The mask is only used when the
outline has at least 150 points: a rough sketch would cut through real territory, so it is ignored. Region shapes are
matched to region codes by name, falling back to the shape that contains the region's known centre. In production, serve
static files (WhiteNoise or your web server) so `/static/core/ghana.geojson` is reachable. If you previously set
`MAP_DEFAULT_BASEMAP=esri-dark` in `.env`, remove it (or set `none`) to get the regions-only view.

## Map size

The map column is as wide as Ghana's shape needs, up to 72% of the page and up to 118% of the window height (a little scrolling is normal), so Ghana fills its whole column.

## Dispatch Advisor and units on the map

The dashboard has a **Show response units** switch on the map (agency colours; faded = busy, hollow = offline) and a
**Dispatch Advisor** panel: choose an open incident and it lists the recommended units nearest first, draws dashed
lines from the incident to the units it suggests, and repeats the warnings (busy units left out, no exact location,
nothing in range). Advisory only; nothing is sent to any unit. Roles that can read incidents get the advisor; roles
that can read the registry (including Oversight) get the units layer. `GET /api/units/map/` feeds the layer.

## Configuration (.env)

Copy `.env.example` to `.env` (the app loads it automatically via python-dotenv) and fill it in. Generate secrets with
`python -c "from django.core.management.utils import get_random_secret_key as g; print(g())"` for `DJANGO_SECRET_KEY`
and `python -c "import secrets; print(secrets.token_urlsafe(48))"` for `AUDIT_SEAL_KEY`. Never commit `.env`.

## Citizen registration and reporting

Members of the public register at `/report/` with a **Ghana Card** (`GHA-XXXXXXXXX-X`) or, if they are nationals of
another ECOWAS state, an **ECOWAS card** (issuing country + number), then report incidents with a pinpoint location.

**Registration.** Name, mobile number, card, password, consent. A 6-digit code is texted to the phone (10-minute expiry,
5 attempts, 60-second resend gap, 5 sends/hour) and the account stays inactive until it is confirmed. The card number is
never stored: only a keyed HMAC (so one card cannot open two accounts) and its last four characters. Close-account erases
name, phone and card data and keeps reports without a reporter.

**What is and is not verified.** The phone number is verified. The card number is *self-declared*: there is no NIA
integration, so every account is labelled "not verified" to responders. Someone could therefore register with another
person's card number from their own phone. Plug a verifier into `citizens/identity.py` (under NIA's terms) to change this.
Until then treat reports as unverified tips, which is how the platform presents them.

**Reporting.** The form (`/report/new/`, phone-first, works on a map or without one) captures:
- a category and description (triage suggests type and severity from the words, as for incidents);
- a location in one of three ways: **phone GPS** (with its accuracy; poor fixes are refused), a **pin dropped or dragged
  on the map**, or **region + written landmark** when neither works. Locations outside Ghana are rejected;
- "this is an emergency" (shows a call-112 prompt and raises severity to at least HIGH), and "keep my identity from
  responders" (responders never see who it was; the platform still records it, to deal with false reports).
Safeguards: 5 reports/hour and 20/day per citizen, a retry token so a flaky connection cannot create duplicates, and
nearby same-category reports within 45 minutes are linked as corroboration of the first (3, 5 and 9 citizens raise an alert).

**Responder side.** Roles that read incidents see a **Citizen Reports** panel on the dashboard (and the reports on the
map). Roles that write incidents (Police, GNFS, System_Admin) can acknowledge, reject (with a reason the citizen sees) or
**open an incident** from a report, and see reporter contact details; others see the report only. Contact views are audited.
API: `GET /api/citizen-reports/`, `POST /api/citizen-reports/{id}/acknowledge|reject|promote/`.

**Citizens are not staff.** A citizen session is refused by every staff endpoint, the dashboard and the admin.

**Setup.** `python manage.py migrate`. In development `SMS_BACKEND=console` prints codes in the server window. For real
use write a small SMS backend class for your provider (`citizens/sms.py`) and set `SMS_BACKEND` to its dotted path.
HTTPS is required in production (phone GPS only works on secure pages). The privacy notice at `/report/privacy/` is a draft
for your legal adviser and Data Protection Commission registration (Act 843); emergency numbers shown are 112 (all),
191 (police), 192 (fire), 193 (ambulance).

**Languages.** The citizen pages can be switched between English, Twi and Hausa (Eʋegbe is available but off by default;
choose with `CITIZEN_LANGUAGES=en,tw,ha,ee`). The choice is kept in a cookie. English text is the lookup key
(`{% tr "..." %}`, `citizens/translations.py`); anything not translated shows in English, and phone numbers are never
translated. **The translations are drafts written without a native-speaker review: have fluent speakers check them
(especially the emergency wording) before public launch.** Not yet translated: the long explanatory paragraphs, the
privacy notice, validation messages, and the text inside the report form's script (location prompts, error messages).
Ga is not included: no translation was added rather than guess. To add a language, add a dictionary to `TRANSLATIONS`.

**Front door.** Opening the site in a browser (`/`) shows a public page with two doors: citizens (register with Ghana
Card or ECOWAS card, sign in, report) and staff (staff sign-in to the dashboard). API clients that ask for JSON still get
the endpoint index at `/`. Citizens can also go straight to `/report/`.

**Live incident positions.** Incidents are plotted only if their coordinates are inside Ghana; the map counts the rest
(shown beside the "Live incidents" checkbox) instead of drawing misleading markers. The layer refreshes on incident alerts
and once a minute (`/api/incidents/live/`). Demo data from earlier versions had random coordinates that ignored the
region; `seed_demo_data` now places points inside the incident's own region. To repair an existing demo database:

    python manage.py fix_incident_positions                  # report only
    python manage.py fix_incident_positions --mode relocate  # DEMO DATA ONLY: move them inside their region
    python manage.py fix_incident_positions --mode clear     # or remove the bad coordinates

The map's column is sized from Ghana's shape and your window height, so the map fills its whole column.

**Exact locations.** With the region shapes installed, an incident's region is decided by where its coordinates fall
(real borders, not the nearest region centre): the API overrides a mistyped region and rejects coordinates outside
Ghana, and citizen reports get their region the same way. Citizen reports that still await a dispatcher also appear on
the live layer (dashed markers), and turn into normal markers once opened as incidents. The demo generator places each
incident near a real town inside its own region and names that town. To rebuild an existing demo database that way
(never on real data): `python manage.py fix_incident_positions --mode realign`.

## Directions for responders

Click a live incident marker and press **Directions**, or use **Directions from <unit>** in the Dispatch Advisor. Choose
where the journey starts: a response unit, your own location (browser permission), or a point you click on the map. The
map draws the route and the panel lists turn-by-turn steps (click a step to zoom to it), with the distance and time.
Links open the same trip in Google Maps, Waze, OpenStreetMap or Apple Maps, which suits a phone in the field.

- Routing is requested **through the server** (`/api/directions/`, roles that can read incidents, rate limited, audited
  as `Directions`), so browsers never contact the routing service and only coordinates are sent on.
- `ROUTING_URL` is any OSRM-compatible server. The default is the free public demo server: **light use only, no uptime
  promise, and incident coordinates are sent to a third party.** For production run your own OSRM or Valhalla instance
  (Ghana's OpenStreetMap extract is small) and point `ROUTING_URL` at it, or set it empty to switch road routing off.
- If routing is off or unreachable, you get a labelled **straight-line estimate** (compass heading, distance, rough time)
  and the map-app links, never an empty screen. Times are typical driving times without live traffic; treat them as
  guidance, and road conditions, closures and unmapped streets can differ.
- The links open third-party apps; coordinates go to them only when someone taps a link.

**Voice directions.** In the Directions panel, tick *Voice* to have the route read aloud, press *Read directions aloud*
for the full list, or *Start live guidance* to follow the responder's position: the app announces each turn at about 600 m,
150 m and 40 m ("In 150 metres, turn left onto ..."), says "Recalculating" and asks the server for a new route after
three off-route fixes in a row, and announces arrival. Speech uses the browser's built-in voices (`speechSynthesis`):
free, on the device, no network. Voices are English only; devices generally have no Twi, Ga or Ewe voices, so those
are not offered. Location fixes worse than 100 m are ignored. Live guidance needs location permission and HTTPS (or
localhost). The what-to-say logic is in `core/static/core/guidance.js` and tested with `node tools/test_guidance.js`
(no packages needed; also run in CI). The screen is meant for a passenger or dispatcher: drivers should rely on the voice
prompts or a map app link.

## Response tracking: assigned, en route, on scene, cleared

Dispatchers (roles that can write incidents) press **Assign <unit>** under a recommended unit in the Dispatch Advisor
(or `POST /api/incidents/{id}/assign/ {"unit": "<code>"}`). The **Active responses** panel under the map then shows each
unit, the incident, how long it has been in that stage, and buttons for the next stage. A dispatcher or the agency that
owns the unit can move it along (`POST /api/responses/{id}/advance/`). The order is fixed: assigned, en route, on scene,
cleared (or cancelled until the unit arrives); stages cannot be skipped or reversed, so the recorded times (time to
depart, travel, response, time on scene) are trustworthy. A unit becomes Busy when assigned and Available again when its
last open response is cleared or cancelled (a unit that is Offline is never changed). A coloured line joins each
assigned unit to its incident on the map. Responses that look stuck (assigned over 10 minutes and not moving, or en route
over 90 minutes) are flagged. Every change is audited and raises a live alert.

Run `python manage.py migrate` (adds `incidents.0003_incidentresponse`).

Unknown region codes (for example the "GR" in older test data) can be re-coded with
`python manage.py fix_incident_positions --map-code GR=GA`; check the new region is right for your data.

## Incident report (print or save as PDF)

Every recent incident has a **Report** link, and live incident markers have **Print report**
(`/incidents/<id>/report/`, roles that can read incidents, audited as `IncidentReport`). It is a clean one-page record:
type, severity, status, region (by name), location and coordinates with map links, the description, and a table of
every unit that responded with the time to depart, travel, response and on-scene durations. Use the button (or the
browser's print dialog) to print or save it as a PDF. Printing the dashboard itself no longer prints the live map, which
cannot be printed reliably; the report is the printable record. The "demo, synthetic data" banner on reports follows
`DEMO_ENVIRONMENT` (set it to 0 for a real deployment). Region names also replace the two-letter codes in the dashboard
tables.

## Two-factor sign-in (authenticator app)

Supervisors, oversight staff and System Administrators can read the audit trail,
approve wanted/stolen flags and change the unit registry, so a stolen password
should not be enough. Turn this on with:

    TWOFACTOR_REQUIRED=1
    TWOFACTOR_ROLES=Police_Supervisor,Oversight,System_Admin   # default; superusers are always included
    TWOFACTOR_SESSION_HOURS=12

The staff sign-in page (`/login/`, also served at `/api-auth/login/`) is a
branded two-step screen: password first, then the code screen in the same
look. It works with or without 2FA enforcement.

What happens: after the normal password sign-in, a covered user is sent to
`/security/2fa/` the first time to enrol an authenticator app (Google/Microsoft
Authenticator, Authy, 1Password … any standard TOTP app), confirms with a first
code, and is shown 8 one-time backup codes once. On later sign-ins they are
asked for a 6-digit code at `/security/2fa/verify/`. Until then every page is
redirected, every `/api/` call returns `403 {"code": "2fa_required"}` and the
live-alert WebSocket is refused. Proof is stored in the server session and
lasts `TWOFACTOR_SESSION_HOURS`.

Details and limits:
- Codes follow RFC 6238 (SHA-1, 6 digits, 30 s, ±1 step for clock drift); a code
  can be used once (replay is refused). Backup codes are stored hashed and
  work once.
- Wrong codes are rate-limited with `LOGIN_FAILURE_LIMIT` / `LOGIN_COOLOFF_SECONDS`.
  Enrolment, success, failures and lockouts are written to the audit trail.
- Lost phone: an administrator runs `python manage.py reset_2fa <username>` and
  the user enrols again. Resets are audited. **Enrol your administrators before
  switching enforcement on for them, and keep one superuser's backup codes safe.**
- No QR code: the app is set up by typing the key (or opening the `otpauth://`
  link on a phone). This avoids a third-party QR library or CDN in a security page.
- The secret is stored in the database in the clear (as most TOTP packages do);
  protect database backups accordingly.
- Not covered: the Django `/admin/` login page itself is exempt so staff can
  reach the 2FA pages; everything else under `/admin/` is covered. Citizen
  accounts (`/report/`) do not use 2FA.
- Needs `python manage.py migrate` (adds `core.TotpDevice`).

## End-of-shift summary

`/reports/shift/` (link "Shift summary" on the dashboard; Police, supervisors,
GNFS, NADMO, NSB and admins) shows the last 4, 8, 12, 24, 48 or 72 hours:
incidents by type, severity and region, how many are resolved or still open,
open incidents with no unit assigned after 15 minutes (the "needs attention"
list), unit assignments by status, and response times (median and 90th
percentile from assigned to on scene, travel time, time on scene). Print or save
as PDF from the page. Response times use only timestamps units actually
reported, so a unit that never pressed "on scene" is not counted as zero.
Each view is written to the audit trail. No migration needed.

## Turning two-factor off

Two-factor only runs when `TWOFACTOR_REQUIRED` is true. To go back to
username + password: remove the line from `.env` (or set `TWOFACTOR_REQUIRED=0`),
make sure no `TWOFACTOR_REQUIRED` environment variable is set in the terminal,
and restart the server. Enrolments stay stored and are used again if you turn it
back on. The automated tests ignore this setting, so a value in `.env` cannot
make them fail.

## Hotspot outlook

`/reports/hotspots/` (dashboard link "Hotspot outlook", same roles as the shift
summary) ranks regions by how many incidents are expected in the next 6, 12 or
24 hours. It is a transparent baseline, not machine learning: incidents from the
last 28 days (newer ones count more, half-life 14 days), how activity spreads
across six 4-hour bands of the day, and a 7-day-versus-previous-7-day trend.
Regions are marked High/Medium/Low relative to each other, and any region with
under 10 recent incidents is flagged "low confidence". Use it to position units,
not to predict individual crimes; with demo data the numbers are demo numbers.
No migration needed. Views are audited.

## Street cameras: detection, review and tracking

**What this is.** Cameras (through a small "edge detector" program next to each
one) send *detections* to the platform: fire/smoke, vehicle collision, person
down, unusual crowd, entry to a restricted area, loitering, and *suspected*
violence or weapon. Each detection appears in the dashboard panel "Camera alerts
to review", with the camera's location on the map. **An operator must confirm it
before it becomes an incident**; confirming creates the incident at the camera's
location (type and severity can be overridden), dismissing needs a reason. Both
are audited. Cameras never create incidents by themselves.

**Tracking.** A detector may send an anonymous `track_id` (for example "the same
vehicle"). Once an operator has confirmed an incident, later detections with the
same track id (within 6 hours, while the incident is open) are attached to that
incident automatically and drawn as a dotted path across the cameras that saw it
("Tracked paths" layer). They never create a new incident on their own.

**What it deliberately does not do.** It does not identify people: nothing here
uses face recognition and the camera feature is not connected to the face tools.
It stores no video or images, only an optional link to where footage is kept
(`snapshot_ref`). It does not claim to "detect robbery": a robbery is a human
judgement. The detector can flag things such as a suspected weapon or fight,
and those are marked as unreliable for the operator.

**Set-up.**

1. `python manage.py migrate` (adds `Camera` and `CameraEvent`).
2. Register each camera: `python manage.py register_camera CAM-ACC-0012 --name "Circle Junction" --region GA --lat 5.5700 --lon -0.2170`.
   The key is printed once (only a hash is stored). `--rotate-key` issues a new one, `--disable` retires a camera.
3. Run the detector next to the camera. `tools/camera_edge_example.py --test ...`
   checks the connection; its `detect()` is a placeholder where your trained model goes.
4. Detections are `POST /api/cameras/ingest/` with header `X-Camera-Key`;
   see `incidents/camera_views.py` for the JSON fields. Limits: 60 per minute per
   camera, timestamps must be within 15 minutes, confidence under 0.5 is discarded,
   repeats of the same kind within 2 minutes merge into one alert.
5. Who sees what: Police, GNFS and admins review; supervisors and oversight can look;
   other roles cannot. Cameras use their key, not a login.
6. Clean up: `python manage.py prune_camera_events --days 30` deletes dismissed and
   unreviewed detections (confirmed ones stay with their incident). Schedule it.

**Before real cameras are connected (important).** Street cameras that watch the
public are personal-data processing under Ghana's Data Protection Act, 2012
(Act 843). Before going live get proper legal advice and sort out: registration
with the Data Protection Commission, a lawful purpose and who may view footage,
public signage, how long footage is kept, and access and audit rules. Test any
detector on footage from your own cameras and measure its false alarms. Use TLS
for the platform URL, keep the camera network separate, and treat each camera key
like a password. The platform check here is a workflow, not a substitute for those steps.

### Trying the camera feature on one laptop

You need no real camera system. The laptop webcam plays the camera, the
browser plays the operator.

1. Start the platform as usual (`python manage.py runserver`) and sign in as an
   officer (Police role) at `/dashboard/`. `python manage.py migrate` first if you have not.
2. Register two pretend cameras (second window, same virtual environment). Note each key it prints:

        python manage.py register_camera CAM-LAP-1 --name "Laptop Camera 1" --region GA --lat 5.5600 --lon -0.2050 --demo
        python manage.py register_camera CAM-LAP-2 --name "Laptop Camera 2" --region GA --lat 5.5700 --lon -0.1900 --demo

3. Start the demo (use `--no-window` if the preview window gives trouble; keys then work in the terminal):

        python tools/camera_laptop_demo.py --url http://127.0.0.1:8000 --camera CAM-LAP-1:KEY1 --camera CAM-LAP-2:KEY2

4. Wave a hand in front of the camera: a "motion" detection is sent. Press `f`, `c`, `p`, `g`, `i`, `v` or `w` to send a pretend
   detection of that kind. Within about 20 seconds each appears under "Camera alerts to review" with a purple ring on the map.
5. Click "Confirm: create incident": an incident appears at that camera's position, and the alert leaves the queue.
   Try "Dismiss" too (it asks for a reason).
6. Tracking: press `t` (the demo now adds an anonymous track id), send a detection, confirm it, then press `2` to
   switch to camera 2 and press the same key again. The second sighting joins the same incident and a dotted
   path joins the two cameras ("Tracked paths" layer).
7. Wrong key test: run once with a made-up key; the server answers 401 and an "Access denied" alert is raised.

The webcam is only used by the demo program on your laptop. No picture is sent to the platform. The key presses
are pretend detections to test the workflow; a real detector (a trained model) replaces them later via `detect()`
in `tools/camera_edge_example.py`.

### Camera health, accuracy and escalation

* **Heartbeat.** Cameras call `POST /api/cameras/heartbeat/` (same `X-Camera-Key`) about once a minute; the example
  detector and the laptop demo do this. A camera that goes quiet shows as stale or offline.
* **Camera health page** (`/reports/cameras/`, dashboard link "Camera health"; Police, GNFS, supervisors, oversight, admins):
  online/stale/offline per camera, confirmed / dismissed / waiting counts, the share of decided alerts that were real,
  the same by kind of detection, median time for an operator to decide, and alerts waiting too long.
  Every figure carries its sample size ("too few to judge" under 20 decisions). It measures false alarms, not missed events.
* **Escalation.** `python manage.py escalate_camera_alerts` raises a critical live alert once for each camera alert that has waited
  over 5 minutes (`--minutes N`). Schedule it every minute or two (Windows Task Scheduler or cron).
* No migration needed beyond the earlier camera one.

## Live unit tracking

A responder opens `/unit/track/` on their phone ("Share my position" on the dashboard), picks their unit and presses
Start. The phone's GPS position is sent about every 10 seconds. Dispatchers see the unit moving on the map
("Show response units": a bright ring marks a live position, with a short trail behind it), and **dispatch recommendations,
directions and the active-responses panel use the real position** instead of the station's fixed one.

* **Who can share:** whoever may update that unit's status: Police and supervisors for police units, GNFS for fire units,
  System Administrators for any. Everyone who can read units can see positions.
* **Safeguards:** sharing is started and stopped by the responder; Stop deletes the position at once. A position older than
  5 minutes is ignored (the map falls back to the station). Only the latest position and a 60-point trail are kept, never a
  long history; `python manage.py prune_unit_positions` removes anything older than 12 hours (schedule it). Positions outside
  Ghana, with accuracy worse than 150 m, or that imply travel over 250 km/h are refused; faster than every 4 seconds is ignored.
  Start and stop are in the audit trail (individual pings are not, to avoid flooding it). Limit: 30 updates a minute per user.
* **Phones need HTTPS.** Browsers only give location on secure pages (and on `localhost`). To test from a phone while developing,
  put the server behind a tunnel that gives an https address, or deploy it with TLS. Keep the page open with the screen on:
  browsers pause GPS pages in the background, so this is a browser page, not a background tracker. A native app would be the
  step after this if you need tracking while the phone is locked.
* **Try it without a phone:** `python tools/unit_simulator.py --url http://127.0.0.1:8000 --user <officer> --password <pw> --unit-id <id> --from 6.6885,-1.6244 --to 6.7100,-1.5900 --kmh 60`
  drives a unit along a line; tick "Show response units" on the dashboard and watch it. (Turn two-factor off for the demo.)
* **On a laptop:** the tracker page works on `http://localhost:8000/unit/track/` using the laptop's own location.
* Needs `python manage.py migrate` (adds `UnitLocation`).

### Cameras on poor networks (outbox)

`tools/camera_edge_example.py` and `tools/camera_laptop_demo.py` now keep detections in an outbox file
(`camera_outbox.jsonl`) when the platform cannot be reached. They retry with a growing delay (2 s up to 60 s), send oldest first,
and keep each detection's **original** detection time. The platform refuses detections older than 15 minutes so stale footage
cannot raise a live alarm, so the camera program drops anything that has waited more than 13 minutes. A wrong key or invalid
data is dropped (retrying would never help); a busy or unreachable server is retried. The queue holds at most 200 items.
Treat this as a cover for short outages. For a camera that is offline for hours, the "Camera health" page shows it as offline.

### Unit tracker fix

The tracker page now re-sends the last known position every 10 seconds even when the phone reports no movement
(browsers only call back when the position changes, so a parked unit used to go quiet and be ignored after 5 minutes).

### A first real detector: people, zones and loitering

`tools/camera_detector.py` watches a webcam, video file or RTSP stream and finds **people** with the HOG detector built into
OpenCV (no model download). It follows each person anonymously from frame to frame (short-lived ids like `trk-4`, no faces,
names or appearance stored) and sends three kinds of detection to the platform, where an operator still confirms them:

* **CROWD**: at least `crowd_min` people at once for `crowd_seconds`.
* **INTRUSION**: a person inside a restricted zone you draw, for `intrusion_seconds`. Because a track id is attached, a confirmed
  intrusion is followed across cameras like any tracked incident.
* **LOITERING**: a person staying in view (or in `loiter_zone`) for `loiter_seconds`.

Try it on the laptop (after registering a camera as in the laptop section):

    python tools/camera_detector.py --url http://127.0.0.1:8000 --camera CAM-LAP-1:KEY --config tools/zones.example.json --show

Edit `tools/zones.example.json` to move the red restricted zone (polygon corners as x,y between 0 and 1 across the picture),
set `crowd_min` to 2 to test a "crowd" with two people, and `loiter_seconds` to 15 to see loitering quickly. `--show` needs
the non-headless OpenCV (`pip install opencv-python`); without it the detector still runs and prints what it sends.

Honest limits: HOG is an older method. Expect missed people (dark, far, partly hidden, seen from above) and some false
detections; it does not detect fire, weapons, fights or collisions and identifies nobody. Its logic (zones, tracking, timers,
cool-downs) is unit-tested, but I could not test the people-finding itself on real footage here, so judge it on your own video and
read the result on the "Camera health" page. A stronger deep-learning model can replace `PeopleFinder` later without changing the rest.

## Cameras in the front end

* **Dashboard map:** a "Cameras" layer shows every camera as a round camera marker ringed green (online), amber (stale) or red
  (offline / never seen). Click one for its status, how many alerts wait for review and, for Police/GNFS/admins, a "Watch live"
  button that opens a viewer window. The header also has a "Cameras" link.
* **Camera wall** (`/cameras/`): tiles for all cameras with status, last contact and waiting alerts; press "Watch live" on a tile.
  Offline cameras are listed first.
* **Who sees what:** Police, GNFS and admins may watch; supervisors and oversight see the cameras and their health but not the
  footage; other roles see nothing. The viewing address is only released when an authorised person opens a camera, and **every
  view is written to the audit trail** (`CameraView`). A view closes by itself after 5 minutes and when the page is hidden.
* **No video passes through the platform.** The operator's browser connects straight to the camera's address. Browsers cannot
  play RTSP, so give each camera an `http(s)` address that serves an MJPEG stream (`mjpeg`) or a still image that refreshes every
  2 seconds (`snapshot`). Many IP cameras and video servers offer one of these; otherwise run a small converter next to the camera.
  If the dashboard is on `https`, the camera address must be `https` too (browsers block mixed content). Addresses may not contain a
  username or password. Put such a camera behind a protected video server instead, because the address is sent to viewers' browsers.
* **Set it with:** `python manage.py register_camera CAM-ACC-0012 --view-url http://192.168.1.20:8081/stream --view-mode mjpeg`
  (use `--view-mode snapshot` for a still-image address).
* **Needs** `python manage.py migrate` (two small fields on `Camera`).

### See your laptop webcam in the dashboard

Both `tools/camera_laptop_demo.py` and `tools/camera_detector.py` accept `--serve 8081`, which publishes the webcam at
`http://127.0.0.1:8081/stream` (this computer only). Then:

    python manage.py register_camera CAM-LAP-1 --view-url http://127.0.0.1:8081/stream
    python tools/camera_detector.py --url http://127.0.0.1:8000 --camera CAM-LAP-1:KEY --config tools/zones.example.json --serve 8081

Open `/cameras/` (or click the camera on the dashboard map) and press "Watch live". Sign in as a Police user; supervisors cannot watch.
The detector also prints a progress line every 10 seconds ("analysed N frames, M person(s) in view") so you can see it is working.

### If the camera viewer shows a broken picture

1. While the camera program is running, open `http://127.0.0.1:8081/snapshot.jpg` in a new browser tab. You should see a still picture
   from the webcam. If you do not, the video server is not running (look for the "Live video at ..." line in the camera program's window).
2. Press "Watch live" again and look at the camera program's window: it prints `[video] stream opened by 127.0.0.1` when the browser reaches it.
   No such line means the browser never connected (wrong address registered, or the address was changed after the page loaded: reload the dashboard).
3. The viewer now says "Connecting to the camera…", and after 8 seconds without a picture it shows the address it tried, with a link that opens it in a new tab.
4. Fallback that works in every browser (a new still picture every 2 seconds instead of a continuous stream):

        python manage.py register_camera CAM-LAP-1 --view-url http://127.0.0.1:8081/snapshot.jpg --view-mode snapshot

### Camera viewer window stuck open (fixed in v35)
The viewer's dark overlay was visible as soon as the dashboard loaded and Close could not hide it. It now stays hidden until you press "Watch live" and Close / Esc / clicking outside all dismiss it.

### Camera viewer fallback (v36)
If the live stream gives no picture within 4 seconds, the viewer switches by itself to still pictures refreshed every second from the same camera program (`/snapshot.jpg`). If that also fails, it says the camera program is not running. A camera shown as "offline" with a last contact many hours ago means its program is not running now.

### Detect cameras on this computer (v37)
On the Cameras page (/cameras/), operators with review rights see **Detect cameras on this computer**. The browser asks for camera permission, lists every webcam it finds and each gets a Watch live button. Nothing is registered, uploaded or stored; the picture goes straight from the camera to the screen and closes after 5 minutes. Only one program can use a webcam at a time, so close the camera detector (or Teams/Zoom) first if the browser reports the camera is busy. Automatic incident detection still needs the detector program or a registered camera.

### Camera wall: all cameras, full screen, snapshot, recording (v38)
- **Watch all / Stop all** opens every viewable camera (registered ones and webcams on this computer) side by side.
- Each live picture has **Full screen**, **Snapshot** (PNG) and **Record** (WebM, max 5 minutes). Files are saved by the browser to the operator's own computer, stamped with camera name and time. The platform stores nothing; it only writes `CameraCapture` (snapshot/recording, camera code, user) to the audit trail.
- Saving pictures from a camera program needs it to send a permission header. The bundled `tools/mjpeg_server.py` now does this for the dashboard origin only (`http://127.0.0.1:8000`, `http://localhost:8000`). For another address set `GSP_ALLOW_ORIGIN` before starting the detector. Cameras that do not send it can still be watched, just not captured.
- Restart the camera detector after updating so it picks up the new permission header.

### Watch all finds this computer's cameras too (v39)
**Watch all** first looks for the webcams on the computer you are using (the browser asks for permission once), adds them to the wall, then opens every camera together. Once permission has been given, the page lists the local cameras by itself when it loads and again when a camera is plugged in or removed. Press **Watch live** on a single tile to open just that one.

### Possible same movement between cameras (v40)
`GET /api/camera-events/possible-links/` and the map layer **Possible same movement (leads)** join detections of the same kind on different cameras when the time and distance between them fit one journey (a walking-speed hop of a few minutes, or a vehicle collision scene left at road speed). Fires, crowds and people who are down never link, because they do not travel.
This is a lead for an operator, **not an identification**: it uses only camera positions, times and the kind of detection, never faces or bodies, and it says so on the map. Lines are orange when the speed needed is comfortable and yellow when it is stretched.
Tuning values live at the top of `incidents/camera_links.py`.

### Evidence pack (v41)
On the printable incident report, roles **Police, Police_Supervisor, Oversight and System_Admin** see **Download evidence pack (ZIP)** (`/incidents/<id>/evidence-pack/`). The ZIP holds `incident.json`, `timeline.csv` (reported, each unit's assigned / en route / on scene / cleared, camera detections and reviews, in time order), `responses.csv`, `camera_sightings.csv`, `audit_trail_status.json`, `README_VERIFY.txt` and a `manifest.json` with a SHA-256 fingerprint of every file.
- It contains **no video, images, or personal records**; linked persons and vehicles are only counted. Spreadsheet cells that could run as formulas are neutralised.
- Every export is written to the audit trail (`EvidenceExport`, with the pack's **seal**). Check a pack later with
  `python manage.py verify_evidence_pack path\to\pack.zip --expect-seal <seal from the audit trail>`
  Any edited, added or removed file is reported. Without the audit seal the check proves the pack is internally consistent; with it, it also proves the pack is the one the platform exported.

### Photos on citizen reports (v42)
After sending a report a citizen can attach up to three photos (`/report/api/reports/<reference>/photos/`, sent separately so a slow connection never delays the report). Before anything is kept the photo is **re-encoded as a new JPEG, which removes its hidden GPS position, phone model and date**, shrunk to 1600 px, and refused if it is not a real JPEG/PNG/WebP, over 6 MB, or has too many pixels. Photos live in the database (never on a public path) and are shown to staff only on click, with every view in the audit trail (`CitizenPhotoView`). They are deleted after 90 days, or 365 days when the report became an incident: `python manage.py prune_report_photos` (set `CITIZEN_PHOTO_RETENTION_DAYS` and `CITIZEN_PHOTO_PROMOTED_RETENTION_DAYS` in `.env`). Evidence packs list each photo's fingerprint, not the photo. **Run `python manage.py migrate` (citizens 0002) and `pip install Pillow`.**

### Camera setup page and demo walk-through (v42)
- **Camera setup** (`/cameras/setup/`, System_Admin only; link on the Cameras page): register a camera with a code, name, region, position ("Use my location" fills it from the browser), optional viewing address and mode. The camera key is shown **once**, together with a ready-to-run detector command. Cameras can also be given a new key, retired or reactivated. Every action is in the audit trail (`CameraSetup`). The `register_camera` command still works.
- `DEMO_WALKTHROUGH_2026.md` is the click-by-click order for presenting the current build, with the questions to expect and honest answers.

### Citizen page works with poor signal and installs on a phone (v43)
- **Installable:** `/report/` has a manifest and icons, so a phone can "Add to Home screen" and open it like an app.
- **No signal:** a service worker (`/report/sw.js`, limited to `/report/`) keeps the report form and map library on the phone after one visit. With no signal the citizen can still write the report; it is **saved on the phone** (`static/citizens/offline.js`), the page says plainly that it has *not* reached responders, and it is sent automatically when the signal returns (or by "Try sending now"). Retrying is safe: the report's own token stops a duplicate.
- Saved reports belong to the account that wrote them, expire after 2 days, and are deleted (after a warning) when the citizen signs out, so the next person on a shared phone never sends them. At most 5 wait at once.
- Responders see "written on the phone at …, sent late (no signal)". That time comes from the phone's clock, so it is shown only when it is in the last 48 hours and not in the future.
- Not covered: photos need signal (they are sent after the report and can be skipped); map pictures are not available offline, but the pin and "Use my location" still work. Background upload while the page is closed is not done; that needs a real mobile app.
- Service workers need `https://` (or `http://127.0.0.1`). Deploy the citizen pages over HTTPS.

### "My unit" page: assignment and one-tap status (v44)
`/unit/track/` now also shows the selected unit's open assignment (what and where, refreshed every 15 s): **Directions**, then big buttons **I am on my way → I have arrived → Finished**, and **Stand down**. They call the same audited response API as the dispatcher's panel, so times appear on the dashboard and in the incident report at once. The Directions button opens the officer's own maps app with the incident's coordinates (that location is sent to that maps service by the officer's phone; use the dashboard's built-in directions where that is not acceptable).
Tests now use a fast password hasher (`manage.py test` only); the last full run took 5 minutes, mostly password hashing.

### Response performance report (v45)
`/reports/performance/?days=7|14|30|60|90` (same roles as the shift summary; link on the dashboard; printable): number of unit assignments, median and 90th-percentile time from assignment to "on scene", the share that met the target time, a week-by-week trend, and breakdowns by agency, severity and region, with the five slowest arrivals. Slow responses that are still open count as late rather than disappearing from the figures; cancelled ones are not judged. Each view is audited (`PerformanceReport`).
**The target minutes (CRITICAL 10, HIGH 15, MEDIUM 30, LOW 60) are placeholders, not official standards.** Set the real ones with `PERFORMANCE_TARGETS_MIN = {'CRITICAL': 8, ...}` in `settings.py`.

### Rehearsal fixes (v47)
- **The command printed by Camera setup was wrong** (it ended `--url` with `/api/cameras/ingest/`, but the camera programs add that path themselves, so they would have got "not found"). It now prints `--url http://127.0.0.1:8000`. The setup page also says which viewing address to use for a laptop webcam.
- `DEMO_WALKTHROUGH_2026.md` was checked against the code and corrected: exact simulator and test-detection commands; use the detector's own picture (not "Detect cameras on this computer") while the detector is running, because it holds the webcam; button names as they appear; the wanted-flag request has no dashboard form yet (it is sent on `/api/flag-requests/`).

### Flag request form on the dashboard (v48)
Police and Police_Supervisor see **Request a Wanted / Stolen Flag** on the dashboard (before, requests could only be sent on `/api/flag-requests/`). Choose person-wanted, vehicle-stolen or vehicle-wanted and set or clear; find the record by Ghana Card number or plate (the lookup is audited like any other); the page shows who or what was found and whether the flag is currently set; give a reason (20+ characters), a case or warrant reference and a review date (defaults to 30 days; the limit is 90 days for wanted, 180 for stolen). It posts to the same `/api/flag-requests/`, so every rule (different approver, lapse date, audit trail) is still enforced by the server, and nothing changes until a different supervisor approves.

### Note on `/sw.js` 404 lines in the server log (v49)
This platform's only service worker is `/report/sw.js` (citizen pages). If the log shows `Not Found: /sw.js`, the browser is re-checking a service worker that **another project** once registered on the same address (`127.0.0.1:8000`). It is harmless. To stop it: browser developer tools, Application, Service workers, then Unregister (and "Clear site data" for `127.0.0.1:8000`).

### Reset the demo (v50)
`python manage.py reset_demo --yes` puts the demo back to a clean, repeatable start: it removes incidents, unit assignments, live positions, camera detections, flag requests and citizen reports (add `--keep-reports` to keep those), then re-creates the same synthetic persons, vehicles and incidents. It keeps user accounts, roles, registered cameras, response units, citizen accounts and the **audit trail** (which is never emptied, and records the reset). It refuses to run if `DEMO_ENVIRONMENT=0`, so it cannot be used on a real deployment. Run it before each rehearsal and presentation.

## v51: Oversight review

`/reports/oversight/` (Oversight and System Admin roles) reads the audit trail and shows activity by day and person, the kinds of entry
recorded, whether the sealed audit chain is intact, and a short list of items for a human reviewer: a burst of sensitive lookups in one
hour, night-time sensitive reads, repeated refused requests and many evidence exports. These are prompts, not findings of wrongdoing, and the
thresholds are placeholders (`core/oversight.py`) for the oversight body to set. Opening the page is itself audited as `OversightReview`.

## v52: session guard

A dashboard, camera wall or unit tracker left open after sign-out or session expiry used to keep polling and filling the server log with 403s.
`core/static/core/session_guard.js` now asks `/session/alive/` once when an `/api/` call is refused. If the session has really ended, the page
shows a "Sign in again" bar and stops calling the API. If the session is fine (the role simply may not use that call) nothing changes.
`/session/alive/` returns only `{"signed_in": true|false}` and writes no audit entry.

## v53: field update queue

On the unit tracker page, an assignment tap ("I am on my way", "I have arrived", ...) made with no signal is saved on the phone with the time of
the tap (`core/static/core/field_queue.js`, in the browser's local storage) and sent when the connection returns. The server accepts that
`happened_at` only if it is not in the future, not older than 6 hours and not before the response's own earlier stage; otherwise it uses its own
time (`incidents/response_rules.resolve_happened_at`). The audit entry records how late the update was (`sent_late_seconds`). If the dispatcher has
already changed the assignment, the saved update is refused by the normal stage rules and the officer is told.

Limit: the tracker page itself is not cached for offline use, so the queue works when the page is already open as the signal drops. Opening it
fresh with no signal needs a service worker for `/unit/track/`, which is not built yet.

## v55: the field page opens with no signal

`/unit/sw.js` (scope `/unit/`) is a small service worker that saves the unit tracker page and its two scripts on the phone, so the page opens
without signal and the offline tap queue (v53) can be used from a cold start. It never caches `/api/` answers. The saved page is used only when
the network fails. If the server answers with a redirect to the sign-in page, or the page sees that the session has ended, the saved page is
deleted, so the next person on a shared phone does not see it. Open `/unit/track/` once with signal, signed in, to save it.

Limits: the saved page still shows the unit list of the person who last opened it until the session ends or the phone is online again, and the
position sharing itself needs GPS, which does not need signal but the sending does.

## v56: incident timeline

`/incidents/<id>/timeline/` (Police, Supervisor, GNFS, NADMO, NSB, Oversight, System Admin) shows one incident's history in order: the citizen report
(by reference only, never the citizen), camera detection and the operator's decision, incident opened, each unit's assignment, departure, arrival and
clearing, with who did each step, the time since the first signal and since the step before. A wait of 10 minutes or more before a step is marked
(placeholder limit in `core/incident_timeline.py`). It is a prompt to ask why, not a finding. Opening it is audited as `IncidentTimeline`. It is
linked from the incident report page.

## v58: timeline links

The dashboard's incident table and the map popup now link to each incident's timeline (`/incidents/<id>/timeline/`) next to the printable report.

## v60: CSV downloads

The oversight review (`?download=csv&part=findings|people|daily|kinds`) and each incident timeline (`?download=csv`) can be downloaded as CSV for a
spreadsheet. Cells that start like a formula (`=`, `+`, `-`, `@`) get a leading apostrophe so a spreadsheet shows them as text
(`core/csv_export.py`). Downloads follow the same role checks as the pages and are audited (`OversightExport`, `TimelineExport`); both count as
"sensitive" in the oversight review, so a burst of exports is itself flagged.


## v61: face case and tracking (demo, synthetic data)
A restricted lane for a serious crime where a face is captured on camera. It is separate from camera alerts, which stay face-free.
* **Registry stand-in:** `identities.RegistryDetail` holds synthetic address, digital address, phone, next of kin and fingerprint/photo *references* for every demo person (`python manage.py seed_registry_details`; `reset_demo` runs it). No real fingerprint or photo exists anywhere.
* **Flow:** open a case (`POST /api/face-cases/` with case reference, reason, and a face embedding or a camera sighting id) -> ranked POSSIBLE matches, masked, no names -> the officer confirms one after comparing both images and writing why -> full registry record -> request tracking -> a *different* supervisor approves -> sightings of that face are listed in time order for 12 hours, with impossible jumps between cameras marked -> the case closes itself.
* **Cameras** send an embedding, not an image, to `POST /api/face-sightings/` (X-Camera-Key). Raw sightings are deleted after 24 h (`prune_face_sightings`, run hourly).
* **Demo:** `python manage.py face_demo_sighting --card <PIN>` simulates a suspect crossing several cameras. Needs at least two registered cameras.
* **Switch:** `FACE_TRACKING_ENABLED` (on only when `DEMO_ENVIRONMENT` is on, unless set).
* **Page:** `/face-cases/` (Police, NSB, Admin open cases; Supervisors see a decision queue with no faces or names; dashboard link). Pick the scene face from recent camera sightings, compare, confirm, request, approve, then watch the path.
* **Not done yet:** a real face model. Thresholds in `core/face_tracking.py` are placeholders.
* **Before any real use:** NIA authorisation (L.I. 2523), a data protection impact assessment (Act 843, biometric data), and an independent accuracy and bias test on real faces. Wrong matches can harm innocent people.


## v63: send a unit to check (verification dispatch)
For a camera alert or citizen report nobody has confirmed yet, the nearest available units are listed and a dispatcher can send one to look.
* **Page:** `/checks/` (dispatch roles; link on the dashboard). Lists unconfirmed camera alerts and citizen reports, then the nearest available units of the right agency (fire alert -> GNFS, medical -> ambulance, otherwise police; can be overridden). Live position is used when fresh, otherwise the station.
* **Field side:** the unit's own page (`/unit/track/`) shows a "Please check" card with directions, *On my way*, *I am at the place*, and *Report what I found* (real / false alarm / could not tell, plus words). With no signal, taps are saved on the phone (see v67).
* **Safeguards:** a check never opens an incident; the dispatcher still confirms or dismisses on the dashboard. A unit is on one job at a time; at most 3 units per alert; reports need an outcome and a note; everything is audited and raised as an alert (a REAL report is a warning).
* **API:** `/api/check-requests/` (list, send), `/sources/`, `/nearest/`, `/<id>/advance/`. Model `CheckRequest` (migration 0008).
* Distances are straight-line times a road factor; ETAs use a flat speed. Placeholders, like the rest of dispatch.


## v65: act on the check result
When a unit reports back, `/checks/` now offers **Open an incident** or **Close as nothing found** next to the result (`POST /api/check-requests/<id>/decide/`). The dispatcher decides whatever the unit said; closing a "real" report asks for confirmation. Opening uses the normal camera-confirm / citizen-promote rules; closing a camera alert records the unit's words as the reason, and closing a citizen report shows the citizen only a neutral line (never the officer's notes). Other units still heading to the same alert are stood down and freed. The check steps appear on the incident timeline. Model change: `CheckRequest.decision`, `decided_at`, `incident` (migration 0009).


## v66: check figures in the performance report
`/reports/performance/` now has a *Checks* section: alert first seen to unit sent, sent to at the place, sent to reported back (median and 90% within), counts by source, how many were real or false alarms, how many dispatcher decisions went against the unit's finding, and checks still open after 30 minutes (counted, not hidden). The 30-minute limit is a placeholder (`core/check_stats.py`). It describes the process, not individual officers.


## v67: check updates work with no signal
The unit's "Please check" card now uses the same phone-side queue as assignments (`core/static/core/field_queue.js`; items carry a `kind`, and a report also carries its outcome and words). "I am on my way", "I am at the place", stand-down and *Report what I found* are saved with the time of the tap when there is no signal, shown as "Waiting to send", and sent in order when the connection returns (every 15 s and on the browser's *online* event). The officer can carry on from the last saved tap, so a whole trip can be recorded offline.
* **Server:** `POST /api/check-requests/<id>/advance/` accepts `happened_at` (needs a time zone). It is believed only if not in the future, not older than 6 hours and not before the check's earlier stage (same rule as assignments, `response_rules.resolve_happened_at`); otherwise server time is used. The audit entry records `sent_late_seconds`. A bad `happened_at` is a 400 and changes nothing.
* **Safeguards:** a report is checked on the phone (outcome and at least 10 characters) *before* it is saved, so it cannot fail after the signal returns. If the server refuses a saved update (the dispatcher cancelled or decided meanwhile) the officer is told and shown their own report words so they can radio them. A replay that had already reached the server ("Already ...") counts as sent. Saved items older than 6 hours are dropped; at most 20 are kept.
* **Limits:** local storage on one phone, so clearing browser data loses waiting taps; a saved tap is not seen by the dispatcher until it is sent, so a long wait is still a long wait (the dispatcher's page shows the last stage the server knows). Needs a real-phone test.
* **Tests:** `node tools/test_field_queue.js` (queue behaviour) and five new cases in `incidents/tests/test_check_requests.py`.


## v68: pop-up and sound for a "real" check report
When a unit reports **Real: needs an incident**, dispatchers get a red banner at the top of the dashboard and of `/checks/` (`core/static/core/check_alert.js`).
* **Banner:** says what the unit reported and the officer's words, with *Review now* (jumps to that row on `/checks/`), *Sound off/on* and *Dismiss*. It stays until the report is decided or dismissed, and the page title shows a count. It says "You decide": the unit's finding is never presented as fact.
* **Sound:** a short three-tone signal when a live report arrives, repeated once a minute, at most 3 times, while nobody has decided. A report replayed when the page loads shows the banner but stays silent. Browsers block sound until the page has been clicked once, so the banner says "Click anywhere on the page to allow sound". The on/off choice is remembered on that browser.
* **Checked against the server first:** every alert is matched with `/api/check-requests/`. A role that cannot decide checks gets a 403 there, so shows nothing; a report already decided is not shown; a banner disappears within 15 s of a decision made on another screen (at once on `/checks/`). The dashboard loads the script only for roles that can decide (`can_decide_checks`: Police, GNFS, Admin).
* **Only for REAL:** false alarms and "could not tell" reports do not raise it. They stay in the normal alert feed and the checks table.
* **Limits:** needs the live alert feed (WebSocket) to be connected. If it is down, the banner appears when the page next loads, silent. Sound has not been tried on a phone or with speakers in a control room. The repeat interval and count are placeholders.
* **Tests:** `node tools/test_check_alert.js` and three new cases in `incidents/tests/test_check_requests.py`.


## v69: Render deployment, step-by-step guides, demo helpers
* **Render:** `render.yaml` (blueprint: web service + PostgreSQL), `render_build.sh` (install, collectstatic, migrate, `bootstrap_demo`), `render_start.sh` (background housekeeping + `daphne`). Guide: `DEPLOY_RENDER.md`. Testing guide for the deployed demo: `TESTING_GUIDE.md`.
* **Settings:** `DATABASE_URL` is read when set (`ghana_security_platform/deploy_env.py`), the platform's `RENDER_EXTERNAL_HOSTNAME` is allowed automatically (with its https origin), and WhiteNoise serves `/static/` when installed (added to `requirements.txt`; without it, local DEBUG runs as before).
* **`bootstrap_demo`:** creates the nine demo users (shared `DEMO_USER_PASSWORD`, 12+ characters), synthetic data, registry details, stand-in units and two demo cameras. Does nothing if the demo exists. **Refuses unless `DEMO_ENVIRONMENT` is on.**
* **`run_housekeeping`:** a loop for hosts with no cron: escalates unreviewed camera alerts every minute; hourly it deletes old face sightings and unit positions and lapses flags; every 6 hours it trims alert replay and old camera detections (`core/housekeeping.py`). The audit **seal** is not scheduled there (the file would not survive a restart).
* **Citizen codes on a hosted demo:** the `console` SMS backend (codes written to the log) is still refused when `DEBUG` is off, unless `SMS_ALLOW_CONSOLE=1` **and** `DEMO_ENVIRONMENT` is on. Fake numbers only.
* **Face demo without a shell:** a demo-only button on `/face-cases/` (`POST /api/face-sightings/demo/`, Police/NSB/Admin) does what `face_demo_sighting` does. Refused outside a demo environment; audited as `FaceDemoEscape`.
* **`tools/send_test_alert.py`:** sends one test camera alert from any computer with Python (standard library only).
* **Limits:** free Render sleeps after 15 minutes without traffic and its free database expires after 30 days; there is no shell on the free web service. None of this is a real deployment: no real data, no demo accounts in production.
* **Tests:** 20 new (`core/tests/test_deploy.py`, `citizens/tests/test_sms_console.py`, two in `incidents/tests/test_face_cases.py`).
