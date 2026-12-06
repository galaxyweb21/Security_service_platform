# Live demo walk-through (current version, about 15 minutes, or about 20 with steps 15 to 17)

Synthetic data only. Say so at the start, and point at the red banner on the dashboard. `DEMO_SCRIPT.md` has the older talk
track and the pilot proposal; this page is the order to click things in the current build.

## Before the meeting (10 minutes)
*Commands checked against the code of v46; the full test suite (199 tests) passed on the presenter's machine.*
1. `python manage.py migrate` then `python manage.py seed_demo_data`, `setup_demo_users` (write the passwords down), `load_units`.
2. `python manage.py fetch_ghana_boundary` once (needs internet) so the map shows Ghana's real outline and regions.
3. `python manage.py fix_incident_positions --mode realign` if any incident sits in the wrong region.
4. Start the server (`python manage.py runserver`). The camera program is started in step 7 below, after you register the camera. The setup page prints the exact command; it looks like `python tools/camera_laptop_demo.py --url http://127.0.0.1:8000 --camera CODE:KEY --serve 8081`. Note that `--url` is the site address only, with no `/api/...` on the end.
5. Optional, so a unit moves on the map: `python tools/unit_simulator.py --url http://127.0.0.1:8000 --user <police user> --password <its password> --unit-id <unit number> --from 5.6037,-0.1870 --to 5.5600,-0.2057`. Find unit numbers with `python manage.py shell -c "from incidents.models import ResponseUnit as U; print([(u.pk, u.code) for u in U.objects.all()[:5]])"`.
6. Open three browser windows, signed in as **Police**, **Police_Supervisor** and **Oversight**. Keep a phone or second tab ready for the citizen page `/report/`.
7. Check the day before: `python manage.py test core incidents citizens` passes.

## The story, in order
| # | Show | Say | Role |
|---|------|-----|------|
| 1 | **Dashboard**, red demo banner, counters, Ghana map | One screen for police, fire, ambulance and disaster teams. Regions are coloured by workload. | Police |
| 2 | **Citizen report** on the phone: register with Ghana Card, choose a place on the map, attach a photo, send | Anyone can report with an exact pin. The reference number comes back; the photo's hidden GPS is removed. | Citizen |
| 3 | Back on the dashboard: the report appears live | Triage suggests the type and severity. Duplicates from nearby people are merged and counted. | Police |
| 4 | **Open the photo** ("view 1"), then press **Open incident** on the citizen report | Each look at a citizen's photo is recorded. | Police |
| 5 | **Dispatch advisor**: nearest suitable units, **Directions** with voice | The nearest police, fire or ambulance unit with an estimated arrival. Voice guidance reads the turns. | Police |
| 6 | Unit moves on the map; **Response tracking**: en route, on scene, cleared | Times are measured for every response. | Police |
| 7 | **Camera setup** (admin): register a camera with viewing address `http://127.0.0.1:8081/stream`, copy the command it prints and run it in a second window | Cameras are added in the browser; keys are shown once and stored only as a fingerprint. | System_Admin |
| 8 | **Cameras**: Watch live on the registered camera (the detector's picture), then full screen, snapshot, record | One wall for every camera, like a control room. Footage goes straight from camera to screen and is never stored by the platform. **Do not press "Detect cameras on this computer" while the detector runs: it is already using the webcam, so the browser reports it busy.** Use that button when the detector is stopped. | Police |
| 9 | Walk in front of the laptop camera: a **camera alert** appears; press **Confirm: create incident** | The camera never creates an incident by itself. An operator confirms. No face recognition. | Police |
| 10 | *Optional.* **Possible same movement** layer. It needs the same kind of detection on two cameras a few minutes apart: register a second camera and send it a test with `python tools/camera_edge_example.py --url http://127.0.0.1:8000 --camera CODE2 --key KEY2 --test`; otherwise describe it and skip | A lead for the operator: same kind of event, plausible time and distance. Not an identification. | Police |
| 11 | **Wanted / stolen flag**: as Police use **Request a Wanted / Stolen Flag** (find a person by Ghana Card number or a vehicle by plate, give a reason, a case or warrant reference and a review date); then as a *different* Police_Supervisor approve it in **Flag Approvals** | Two people are needed to put someone or something on a wanted list. Try approving your own request and show that it is refused. | Police, Supervisor |
| 12 | **Incident report** and **Evidence pack** (ZIP), then `verify_evidence_pack` | A case file with fingerprints. Change one file and the check fails. | Police |
| 13 | **Audit trail** as Oversight, then `verify_audit_trail` | Every look-up and export is written to a chain that shows tampering. | Oversight |
| 14 | **Shift summary** and **Hotspot outlook** | A handover page and an outlook of where incidents are likely, from past incidents only. | Supervisor |
| 15 | **Incident timeline**: on the dashboard incident table click **Timeline** on an incident that has a unit assigned and advanced | One page shows the report, the camera decision, the incident opening, each unit's steps and who did them, with waits of 10 minutes or more marked. | Supervisor |
| 16 | **Oversight review** (dashboard link, or go straight to `/reports/oversight/`; Oversight role only) | Audit activity by day and person, whether the sealed chain is intact, and prompts for a human reviewer. Say clearly that the thresholds are placeholders and the page names no one as at fault. | Oversight |
| 17 | **Field page with no signal** on a phone: open `/unit/track/` signed in, switch to airplane mode, reopen it, tap a status, switch the signal back on | The page opens from the saved copy. The tap shows "Waiting to send" with its time and goes through when the signal returns. Try this on the phone before the meeting; it has only been checked in a desktop browser. | Police |
| 18 | **Face case** at `/face-cases/`: first run `face_demo_sighting` (needs 4 to 6 registered demo cameras). As Police pick the first sighting, search, confirm the candidate, request tracking. As a *different* Supervisor open `/face-cases/` and approve. Back as Police the path appears | A face is turned into possible matches, a person decides, a second person approves, and the path across cameras appears and ends by itself. Show that the same person cannot approve their own request. Stress: possible matches only, synthetic data. | Police, Supervisor |
| 19 | **Send a unit to check**: create a camera alert or a citizen report, then open `/checks/` as Police. Pick the alert, see the nearest units, send one. On a phone (or a second browser) open `/unit/track/` as a Police Supervisor, choose that unit, tap *On my way*, *I am at the place*, then *Report what I found*. Back on `/checks/` the result appears; click **Open an incident** or **Close as nothing found**, then open the incident's **Timeline** to see the check steps | The nearest officer is sent to verify before anyone raises an incident. Show that no incident was created and the dispatcher still decides. Stress: rough distances, demo units. | Police, Supervisor |
| 20 | **Check with no signal**: on the phone, with a check sent to that unit, switch to airplane mode and tap *On my way*, *I am at the place*, then *Report what I found*. Switch the signal back on | Each tap shows "Waiting to send" with its time; after the signal returns, `/checks/` shows the stages with the times of the taps, not the time they arrived. Not yet tried on a real phone: do that before the meeting. | Police, Supervisor |
| 21 | **Pop-up for a real report**: keep the dashboard open as Police. As the unit (second browser, `/unit/track/`) report a check as *Real*. Click anywhere on the dashboard once first so the browser allows sound | A red banner appears with the unit's words and a short signal sounds; *Review now* jumps to the result. Close the alert on `/checks/` and the banner goes. A *False alarm* report raises no banner. Not tried with real speakers yet. | Police |
| 22 | **On Render**: follow `DEPLOY_RENDER.md`, then `TESTING_GUIDE.md` on a real phone | A public https address the phone can use for GPS and offline tests. State plainly that it is a demo with made-up data. | Presenter |

## Questions to expect, and honest answers
* **"Is this connected to real systems?"** No. It uses made-up data. The next step would be agreed connections to the real 112, NIA and DVLA systems, under their rules.
* **"Does it recognise faces?"** Camera alerts do not. A separate, restricted face case lane exists for serious crimes: it lists possible matches from the (synthetic) registry, a person decides, a second person approves any tracking, and it ends by itself. It uses made-up faces. Real use needs NIA authorisation, a data protection impact assessment and an independent accuracy and bias test.
* **"Where is the footage kept?"** The platform does not keep or relay it. The operator's browser opens the camera directly.
* **"Data protection?"** Written for the Data Protection Act, 2012 (Act 843): minimum data, consent, retention limits, audit. It still needs a formal review and a data-protection impact assessment before any real use.
* **"Is it secure?"** Role-based access, lock-out, optional two-step sign-in, tamper-evident audit. It has not had an independent security test. That is a required step before a pilot.
* **"How accurate is the detector?"** The laptop detector is a demonstration. Accuracy figures are on the camera health report. A pilot would use a proper detection model and measure it.

## Do not
* Do not claim it is deployed, certified or approved by anyone.
* Do not show real people's faces or national ID numbers.
* Do not leave the demo logged in as System_Admin on a shared screen.
