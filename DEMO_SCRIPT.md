# Ghana Security Services Platform
## Demo Script and Pilot Proposal

**Version:** 1.0 (Prototype)
**Date:** October 2026
**Audience:** Ministry of the Interior, Cyber Security Authority, Ghana Police Service, Ghana National Fire Service, NIA, DVLA
**Status:** Proof-of-concept using synthetic data only. No real citizen data has been accessed.

---

## Part 1: The Talk Track (15 minutes)

### Opening (2 minutes)

> "Thank you for your time. What I'm about to show you is a working prototype
> of an integrated security intelligence platform. It runs entirely on synthetic
> data — 200 fictional persons, 150 fictional vehicles, and 100 fictional
> incidents. No real Ghanaian citizen data has been touched.
>
> The purpose of this demo is not to sell you software. It's to prove a technical
> point: that the security systems Ghana is already building — the 112 emergency
> platform, the AFCAS fire detection system, the NIA identity verification
> platform, the DVLA's VEDIS vehicle registry — can be made to talk to each other
> through a single intelligence layer. That layer is what you're about to see."

### Screen 1: The Dashboard (3 minutes)

*Open: `http://127.0.0.1:8000/dashboard/`*

> "This is the operator's view. At the top, seven live counters show the current
> state of the system: registered persons, wanted persons, registered vehicles,
> stolen vehicles, total incidents, unresolved incidents, and incidents in the
> last seven days.
>
> The map shows incident density by region. Each circle is sized by incident
> volume and colored by severity. Red means the region has twenty or more
> incidents. Green means fewer than five. This is the same view a National
> Signals Bureau operator would use to pre-position resources."

*Point at the "Wanted Persons" and "Stolen Vehicles" tables*

> "On the right, you see the two core lookup use cases: persons flagged as
> wanted and vehicles flagged as stolen. In production, these queries would run
> against NIA's biometric database and DVLA's VEDIS registry — with proper legal
> authorization and audit logging."

### Screen 2: The Face Detection Demo (3 minutes)

*Scroll to the face detection widget*

> "This is the facial detection demo. Click to upload an image — any image with
> a face in it. Watch what happens.
>
> Notice two things. First, the system detects whether a face is present and
> where it is in the image. Second — and this is the critical point — detection
> does NOT identify the person. A separate, more restricted matching tool exists
> in this prototype, but it compares only against synthetic, randomly generated
> records, requires the operator to state a case reference before it will run,
> and returns provisional candidates with masked ID numbers. Real identity
> matching requires NIA's biometric database and authorisation, which this
> prototype does not have.
>
> What you see at the bottom is the SHA-256 hash of the uploaded image. That
> hash is written to the audit log. The raw image is discarded
> immediately. This is what accountable AI looks like: every query leaves a
> trace, but no biometric material is retained."

*Upload a test image to demonstrate*

### Screen 3: The Audit Trail (2 minutes)

*Open: `http://127.0.0.1:8000/admin/auditlog/logentry/`*

> "This is the audit trail. Every create, update, delete, and query is recorded
> here with a timestamp, the actor who performed it, and the specific data
> involved. The face query you just ran appears in this list with the image
> hash and the number of faces detected.
>
> This log cannot be edited or deleted through the application's admin
> interface or API, and the Oversight role has its own read-only window onto it
> at `/api/audit/` — and reading it is itself logged. The prototype can also
> seal the log into a hash chain, so any later edit or deletion is detected when
> Oversight runs the verification. For a real deployment the newest hash must be
> kept in storage the application cannot alter, which is a pilot deliverable.
> That is what makes it usable for independent oversight — a Data Protection Commission auditor or a judicial review
> committee could examine this record and see exactly what was queried, by
> whom, and when."

### Screen 4: The API Layer (2 minutes)

*Open: `http://127.0.0.1:8000/`*

> "Under the dashboard is a clean REST API. Each of these endpoints is a
> building block:
>
> - `/api/persons/search_by_pin/` simulates a Ghana Card verification against NIA
> - `/api/vehicles/lookup/<REG>/` simulates a DVLA/VEDIS registration lookup
> - `/api/incidents/hotspots/` returns aggregated incident data for predictive mapping
> - `/api/face/detect/` handles the face query you just ran
>
> In production, each of these endpoints would be authorized separately under
> a data-sharing agreement. The platform enforces authorization at the endpoint
> level. An operator with access to vehicle lookups does not automatically get
> access to face queries. Separation of duties is built in."

### Closing (3 minutes)

> "What I've shown you is a proof of concept. It answers the question: **can
> this be built?** The answer is yes — with Python, Django, and open-source
> components, in under a week, without a single line of code touching real
> citizen data.
>
> What it does NOT answer is the harder question: **should it be deployed, and
> under what governance?** That requires:
>
> 1. A legal instrument authorizing the data exchange between NIA, DVLA,
>    Police, GNFS, and NSB for security purposes
> 2. A governance framework that includes independent oversight, algorithmic
>    audit, and clear redress mechanisms for citizens
> 3. A staged rollout beginning with a low-risk pilot — for example, verifying
>    Ghana Cards at a single government facility — before any law enforcement
>    integration
>
> The prototype proves the technical path is viable. The next step is a
> conversation about the legal and governance path. I'm here to propose a
> 90-day pilot to design that path with you, not around you."

---

## Part 2: Feature-to-Priority Mapping

This table maps each prototype feature to a documented Ghanaian national priority. Use it when a decision-maker asks "why this, why now?"

| Prototype Feature | Ghana Priority | Authoritative Source |
|---|---|---|
| Ghana Card PIN verification endpoint | National Identification Authority rollout; L.I. 2523 mandates real-time biometric verification for all organizations | NIA Identity Verification System Platform (IVSP) |
| Vehicle registration lookup | DVLA Vehicle Electronic Data Interchange System (VEDIS) launching October 2026 connects DVLA, Interpol, National Security, insurance, GSA | DVLA VEDIS announcement |
| Incident hotspot mapping | National Signals Bureau regional command centers with 60,000 CCTV cameras and 500 new 4G/5G sites | President Mahama's surveillance infrastructure announcement |
| Fire incident integration | GNFS Automated Fire Compliance and Safety System (AFCAS) with 24-hour sensor monitoring | GNFS AFCAS launch |
| Unified emergency response | 112 emergency system with Computer Aided Dispatch, GIS, Location-Based Services | National 112 platform |
| Face detection (not matching) | Cybersecurity Act 2020 (Act 1038) mandates cross-sector engagement and technical support for law enforcement | Act 1038 |
| Audit trail and compliance logging | Data Protection Act 2012 (Act 843) classifies biometric data as "special personal data" requiring heightened protection | Act 843 |
| Data minimization (hash-only logging) | Purpose limitation and data minimization principles under Act 843 | Act 843 |
| Separation of duties at API level | Zero-Trust Architecture recommended by Cyber Security Authority | CSA guidance |

---

## Part 3: Pilot Proposal — The Ask

### Proposed 90-Day Pilot

**Scope:** Design the legal, governance, and technical framework for a single, low-risk integration: **Ghana Card verification at one government facility using the NIA IVSP under L.I. 2523.**

**Objectives:**

1. **Legal:** Draft the data-sharing instrument required to authorize the integration, with review by the Attorney General's office and the Data Protection Commission.

2. **Governance:** Establish an independent oversight committee with representation from the CSA, DPC, judiciary, civil society, and the beneficiary agency.

3. **Technical:** Deploy the prototype's identity verification endpoint into a sandbox environment with NIA's IVSP, using test credentials.

4. **Audit:** Demonstrate the tamper-evident audit trail to the oversight committee and validate that no raw biometric data is retained.

5. **Evaluation:** Produce a public report documenting the pilot's technical performance, privacy protections, and governance findings, including recommendations for scaling to law enforcement use cases.

### Why Start Here

- **It is legally mandated.** L.I. 2523 requires real-time biometric verification for all organizations handling Ghana Cards. This pilot is compliance work, not new surveillance.
- **It is uncontroversial.** Verifying identity at a government facility is a widely accepted use case. There is no law enforcement action, no arrest, no predictive policing.
- **It is reversible.** If the pilot fails — technically, legally, or politically — it can be shut down without affecting any live operations.
- **It proves the hard parts.** If the audit trail, consent framework, and independent oversight work at this scope, they will work at larger scopes.

### What We Need From You

| Item | From Whom | Timeline |
|---|---|---|
| Letter of intent supporting the pilot | Ministry of the Interior | Week 1 |
| Sandbox access to NIA IVSP with test credentials | National Identification Authority | Week 2–3 |
| Legal review of the draft data-sharing instrument | Attorney General's office | Week 4–6 |
| Appointment of oversight committee members | Cyber Security Authority | Week 4 |
| Facility identification for the pilot | Beneficiary agency (TBD) | Week 6 |
| Public announcement of the pilot and its scope | Ministry of Information | Week 8 |

### Deliverables

- A legal instrument ready for adoption
- An oversight committee charter and terms of reference
- A working integration between the prototype and NIA's IVSP in sandbox
- A public report documenting findings and recommendations

### Budget

The prototype has been developed at minimal cost using open-source components. The 90-day pilot would require:

- **Personnel:** 1 senior developer, 1 legal counsel, 1 governance specialist (part-time)
- **Infrastructure:** Sandbox hosting on Ghana's National Data Center (existing allocation)
- **Independent audit:** Third-party review of the audit trail and privacy controls
- **Communications:** Public documentation and stakeholder engagement

The full budget can be scoped once the letter of intent is received. The prototype demonstrates that the technical cost is low — the investment is primarily in legal and governance work.

---

## Appendix A: Technical Architecture Summary

- **Framework:** Django 4.2 with Django REST Framework
- **Database:** PostgreSQL (production-ready; SQLite available for demo)
- **Face detection:** OpenCV Haar cascade (no external model downloads required). **Face matching:** demo-grade thumbnail correlation on synthetic data only — not a trained recognition model
- **Audit trail:** django-auditlog with SHA-256 image hashing (append-only in the app; hash-chain sealing and verification included, off-box hash storage is a deployment step)
- **Deployment:** ASGI app (Daphne). Containerizable; no Dockerfile is included yet
- **Data protection:** Raw biometric material never persisted; only cryptographic hashes logged
- **API security:** Endpoint-level authorization, CSRF protection, configurable rate limiting
- **External dependencies:** the dashboard map loads the Leaflet library and OpenStreetMap tiles from public CDNs; vendor both locally for an air-gapped deployment

## Appendix B: What This Prototype Does NOT Do

This list is as important as the feature list. It shows the prototype is honest about its limits.

- It does **not** store or match biometric data against any real database
- It does **not** connect to NIA, DVLA, Police, GNFS, or NSB systems
- It does **not** perform predictive policing or generate arrest recommendations
- It does **not** call any external service except the browser fetching the map library and tiles (Leaflet, OpenStreetMap)
- It does **not** collect, transmit, or retain any real citizen information
- It does **not** claim to be production-ready; it is a proof of technical feasibility

## Appendix C: Next Steps If Approval Is Given

1. Sign a memorandum of understanding between the sponsoring ministry, the CSA, and the development team.
2. Establish the oversight committee with a formal charter.
3. Obtain NIA sandbox credentials and integrate the prototype with the IVSP in a non-production environment.
4. Run the 90-day pilot at the identified facility.
5. Publish the evaluation report.
6. If the pilot is successful, present the findings to Cabinet and propose a phased rollout.

---

*Prepared by: [Your Name]*
*Contact: [Your Email]*
*Prototype repository: [Local path or private repo URL]*

*This document and the accompanying prototype are provided for demonstration purposes. No real citizen data has been accessed, stored, or transmitted at any point in the development of this prototype.*