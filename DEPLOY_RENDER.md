# Putting the demo on Render (step by step)

**What this is:** a public web address for the DEMO, so you can open it on a real phone and show it to others.
**What it is not:** a real deployment. It holds synthetic data only. Do not type real names, Ghana Card numbers or phone numbers into it.

The project already contains everything Render needs: `render.yaml` (the blueprint), `render_build.sh`, `render_start.sh`.

## What you get

| Piece | What Render makes | Notes |
|---|---|---|
| Web service `ghana-security-platform` | Python 3.11, runs `daphne` (web pages + live alerts) | HTTPS is automatic, which phones need for GPS |
| Database `gsp-db` | PostgreSQL | Free plan |
| Background jobs | `run_housekeeping`, started next to the server | Free plan has no cron. It escalates unreviewed camera alerts every minute and deletes old face sightings, positions and so on every hour |

## Free-plan limits you should know about (checked on Render's own page, December 2026)

* **The service goes to sleep after 15 minutes with no traffic.** The next visit takes about a minute to wake it. An open dashboard keeps it awake because the live-alert feed sends a signal every 30 seconds. Sleeping is why a phone test can feel "dead" at first: open the site and wait.
* **The free database expires 30 days after it is created**, with 14 more days before it is deleted. For a longer test, upgrade the database or recreate it.
* **No shell on the free web service.** Commands such as `reset_demo` cannot be run there. The setup is done in the build step instead, and the face demo has a button (see the testing guide).
* **Files are lost on every restart or redeploy.** The platform keeps its data in the database, so this is fine, but the audit **seal** file (`seal_audit_trail`) is not scheduled on this setup: a seal file that vanishes is worse than none. The oversight page's "sealed audit chain" box may therefore show a question mark. That is expected here.
* 750 free hours a month per account, 512 MB memory, one instance.

If you want no sleeping, a paid web service ("Starter") removes it. Everything else in this guide stays the same.

## Step 1. Put the project on GitHub (private)

Render reads the code from a Git repository. You need a free GitHub account.

1. On github.com press **New repository**, name it `ghana-security-platform`, choose **Private**, and create it empty (no README).
2. In a Command Prompt in your project folder, run these one at a time:
   ```
   cd C:\django\venv\projects\ghana_security_platform
   git init
   git add .
   git status
   ```
   Read the list from `git status`. **`.env` must NOT be in it** (it is already in `.gitignore`). If it is, stop and tell me.
   ```
   git commit -m "Ghana security platform demo"
   git branch -M main
   git remote add origin https://github.com/YOUR-NAME/ghana-security-platform.git
   git push -u origin main
   ```
3. Refresh the GitHub page. You should see the files, including `render.yaml`.

## Step 2. Create the services from the blueprint

1. Sign up or sign in at render.com (you can sign in with GitHub, which also lets Render see your private repository).
2. Press **New +** then **Blueprint**.
3. Choose your `ghana-security-platform` repository and press **Connect**.
4. Render reads `render.yaml` and lists one database and one web service. It asks for **DEMO_USER_PASSWORD**. Type a password of **12 or more characters** that you will remember (for example three words and a number). All nine demo accounts share it.
5. Press **Apply**. The first build takes several minutes (it installs the packages, collects files, builds the database tables and creates the demo data).
6. When the service shows **Live**, the address is at the top of its page, like `https://ghana-security-platform-xxxx.onrender.com`. Copy it.

## Step 3. First check

1. Open `https://YOUR-ADDRESS/healthz/`. You should see `{"status": "ok"}`.
2. Open `https://YOUR-ADDRESS/login/` and sign in as `police_demo` with your password. You should land on the dashboard.

The nine demo accounts are `police_demo`, `supervisor_demo`, `gnfs_demo`, `nadmo_demo`, `nia_demo`, `dvla_demo`, `nsb_demo`, `oversight_demo` and `admin_demo`. They all use the same password.

Then follow **TESTING_GUIDE.md**.

## If something goes wrong

| What you see | Likely cause | What to do |
|---|---|---|
| Build fails at `bootstrap_demo` with "Set DEMO_USER_PASSWORD" | Password empty or under 12 characters | Service > Environment > set `DEMO_USER_PASSWORD` > Manual Deploy |
| "Bad Request (400)" page | The address is not in the allowed list | It is added automatically from Render's hostname. If you added a custom domain, add it to `DJANGO_ALLOWED_HOSTS` and `DJANGO_CSRF_TRUSTED_ORIGINS` |
| Login page loops or "CSRF verification failed" | Open in an old tab from before a redeploy | Close the tab and open the address again |
| Page loads but has no styling | Static files missing | Check the build log shows `collectstatic` finishing; redeploy with **Clear build cache** |
| "Live alerts: disconnected" on the dashboard | The service was asleep or restarted | Wait a minute; it reconnects by itself |
| Site very slow on first visit | The free service was asleep | Normal. About a minute |
| Citizen sign-up asks for a code | One-time codes are written to the log, not texted | Render > your service > **Logs**, search for `SMS to` |

## Changing things

* **Update after I send a new zip:** unzip over your project folder, then `git add .`, `git commit -m "v69"`, `git push`. Render rebuilds by itself. The demo data stays (the setup step skips when it already exists).
* **Start with fresh demo data:** delete the web service and the database in Render and apply the blueprint again.
* **Turn the demo off / stop paying:** Render dashboard > the service > Settings > Delete. Do the same for the database.

## Before this is ever used with real data

Nothing here is suitable for it. See the proposal's section 7: legal review, data protection impact assessment, independent security test, approved hosting in a place the agencies accept, and no demo accounts. Set `DEMO_ENVIRONMENT=0` and the demo-only commands refuse to run.
