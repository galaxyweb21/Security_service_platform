# Testing the deployed demo, step by step

You need: the app address from Render (`https://YOUR-ADDRESS`), the demo password, a laptop, and a phone (Android or iPhone) with mobile data.
Use **two browsers on the laptop** (for example Chrome, plus a private window or Edge) so you can be two people at once.
Write PASS or FAIL beside each step. Screenshots of any FAIL help me fix it.

The nine accounts all use the demo password: `police_demo`, `supervisor_demo`, `gnfs_demo`, `nadmo_demo`, `nia_demo`, `dvla_demo`, `nsb_demo`, `oversight_demo`, `admin_demo`.

---

## Part 1. Basics (laptop, 5 minutes)

| # | Do this | You should see |
|---|---|---|
| 1.1 | Open `/healthz/` | `{"status": "ok"}` |
| 1.2 | Open `/login/`, sign in as `police_demo` | The dashboard, with a map and a "connected" live alert status |
| 1.3 | Look at the live alert feed | Alerts appear as things happen later in this guide |
| 1.4 | Sign out, sign in as `nadmo_demo`, try to open `/checks/` | "Forbidden" (this role may not use it). That is correct |
| 1.5 | Sign in as `oversight_demo`, open `/reports/oversight/` | The oversight review page |

## Part 2. Camera alert, send a unit to check, real report (laptop + phone)

**Set up one demo camera key (once):**

1. In browser A sign in as `admin_demo`. Open `/cameras/setup/`.
2. Find `CAM-DEMO-1`, press the **new key** (rotate) button. **Copy the key. It is shown once.**
3. On your laptop in Command Prompt, from the project folder, send an alert (one line):
   ```
   python tools/send_test_alert.py --url https://YOUR-ADDRESS --camera CAM-DEMO-1 --key PASTE_KEY_HERE
   ```
   You should see `201` (or `200`) and a short answer. If the service was asleep it waits up to a minute.

**Dispatcher (browser A or B): sign in as `police_demo`**

| # | Do this | You should see |
|---|---|---|
| 2.1 | On the dashboard, look at the live feed | "Camera alert to review" |
| 2.2 | Open `/checks/` | The alert under "Unconfirmed alerts and reports" |
| 2.3 | Press **Find nearest units** | A list of police units with distance and "Station" or "Live position" |
| 2.4 | Pick a police unit near the camera (a name mentioning Accra; codes start `POL-GA-`). Press **Send to check** | A row under "Checks in progress" with status **Sent** |

**Unit (phone): sign in as `supervisor_demo`**

| # | Do this | You should see |
|---|---|---|
| 2.5 | Open `/unit/track/` | The "Share my position" page |
| 2.6 | Choose **the same unit** you sent in 2.4 | A "Please check" card with the place and (if you gave one) the instruction |
| 2.7 | Tap **I am on my way** | Dispatcher's `/checks/` shows "On the way" within about 10 seconds |
| 2.8 | Tap **I am at the place** | "At the place" |
| 2.9 | Tap **Report what I found**, choose **Real: needs an incident**, write a sentence (10+ characters), **Send report** | "Report sent. Thank you." |

**Now watch the dispatcher's laptop (this tests v68):**

| # | You should see | |
|---|---|---|
| 2.10 | A **red banner** at the top: "... reports it is real", with the unit's words | |
| 2.11 | A short **three-tone sound** (click anywhere on the page once first; browsers block sound until then) | |
| 2.12 | The tab title shows "(1) REAL check report" | |
| 2.13 | Press **Review now** | `/checks/` scrolls to that row, highlighted |
| 2.14 | Press **Open an incident** | The banner disappears; the row says "Incident opened" with a link to the incident |
| 2.15 | Send another alert (step 3 above) and repeat 2.3 to 2.9, choosing **False alarm** | **No** banner and **no** sound. The result shows in the table |

## Part 3. No signal on the phone (v67)

Use a fresh alert and a fresh check (repeat 2.3 to 2.6 so the phone has a "Please check" card).

| # | Do this | You should see |
|---|---|---|
| 3.1 | On the phone, open `/unit/track/` once with signal so it is saved | The page loads |
| 3.2 | Turn on **airplane mode** | |
| 3.3 | Tap **I am on my way**, then **I am at the place** | Each shows "Waiting to send ... (saved HH:MM)". The next button appears right away |
| 3.4 | Tap **Report what I found**, choose an outcome, write a sentence, **Send report** | "No signal. Saved on this phone ..." and the card shows your report waiting |
| 3.5 | Wait two minutes, then turn airplane mode **off** | Within about 15 seconds the waiting notes disappear |
| 3.6 | On the dispatcher laptop open `/checks/` | The three stages are there. **The times are the times you tapped, not the time the signal came back** |
| 3.7 | (Extra) Repeat 3.2 to 3.4, but before reconnecting have the dispatcher press **Cancel** on that check. Then reconnect | The phone says the server did not accept the update and shows your report words |
| 3.8 | Close the phone browser while still in airplane mode, reopen `/unit/track/` | The page opens from the saved copy (needs 3.1 done first) |

## Part 4. GPS from the phone

GPS only works from **inside Ghana**: the platform refuses positions outside it. If you are elsewhere, skip to Part 5 (everything else still works; units use their station position).

| # | Do this | You should see |
|---|---|---|
| 4.1 | On the phone `/unit/track/`, pick a unit, press **Start sharing**, allow location | "Sharing live position ..." and the "Sent so far" counter rising |
| 4.2 | Keep the screen on. On the dashboard, show the response units layer | A bright ring for that unit |
| 4.3 | Press **Stop sharing** | The position disappears from the map |

## Part 5. Face case demo (synthetic faces only)

Two people are needed: **browser A = `police_demo`**, **browser B = `supervisor_demo`**.

| # | Do this | You should see |
|---|---|---|
| 5.1 | A: open `/face-cases/` | The page with a yellow demo notice |
| 5.2 | A: press **Create a simulated escape (demo)** | The sightings list fills with entries from the two demo cameras |
| 5.3 | A: enter a case reference and reason, choose the first sighting, press **Search the registry** | A list of possible matches with a score and **no names** |
| 5.4 | A: pick one, tick both boxes, write the basis (10+ characters), **Confirm this person** | The registry record appears (synthetic house, phone, next of kin) |
| 5.5 | A: write a reason, **Request approval to track** | "Waiting for a supervisor to approve" |
| 5.6 | A: look for an approve button | There is none. Only a different supervisor can approve |
| 5.7 | B: open `/face-cases/` | A queue showing the case (no faces, no names) |
| 5.8 | B: approve | |
| 5.9 | A: refresh | The path on a small map and a table of sightings, with impossible jumps marked. It says tracking lasts 12 hours |

## Part 6. Citizen report (phone)

| # | Do this | You should see |
|---|---|---|
| 6.1 | On the phone open `/report/` | The citizen portal |
| 6.2 | Register with a **made-up** phone number and a **made-up** card number in the form `GHA-123456789-0` | A request for a one-time code |
| 6.3 | In Render > your service > **Logs**, search `SMS to` | The code. Type it in |
| 6.4 | Send a report (try the offline route too: airplane mode, send, reconnect) | A reference like GSP-XXXXXXXX |
| 6.5 | As `police_demo` open the dashboard | The report waiting for acknowledgement |
| 6.6 | Open `/checks/` | The report under unconfirmed alerts (only if it has a map position) |

## Part 7. Reports

| # | Do this | You should see |
|---|---|---|
| 7.1 | As `police_demo` open `/reports/performance/` | The response figures and the **Checks** section |
| 7.2 | Open an incident's **Timeline** from `/checks/` | The check steps and who did them |
| 7.3 | As `oversight_demo` open `/reports/oversight/` | Activity by day and person. The "sealed audit chain" box may show a question mark: sealing is not scheduled on this host |

## What to send me

For each FAIL: the step number, what you saw instead, the phone model and browser, and a screenshot. If a page errors, also copy the last 30 lines from Render > Logs.

## Things this test cannot prove

* It is one phone on one network. Weak, patchy mobile data in the field is a different test.
* The sound depends on the phone or laptop speaker settings.
* The free host sleeping is a hosting limit, not an app fault.
* It uses made-up data. How it behaves with real agencies' data, networks and cameras is still unknown. That is what the pilot is for.
