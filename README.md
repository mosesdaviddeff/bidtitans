# BidTitans

## Free test hosting: Vercel + Render

The frontend is a Vite single-page app; `vercel.json` sets its production build output and rewrites deep links to `index.html`. The FastAPI API runs as a Render web service defined in `render.yaml`, listens on Render's `PORT`, and exposes `/api/health` for the platform health check. `VITE_API_BASE_URL` points the browser to the API, and `FRONTEND_ORIGINS` controls the API's exact CORS allowlist.

For a $0 test deployment, the Render Blueprint intentionally does not create a Cron service. Render charges at least $1/month for each Cron service. Instead, the free web service runs the scraper at startup and every `JOB_REFRESH_INTERVAL_MINUTES` while awake. Render's free web service sleeps after 15 minutes without inbound traffic, so this schedule is best-effort and pauses while asleep. Uploaded proof files use ephemeral storage on this free setup and can be lost whenever the service restarts or sleeps. Do not use this arrangement for production or durable uploads.

### Deploy

1. Push the project to a Git provider supported by Vercel and Render.
2. Create a free PostgreSQL project on [Neon](https://neon.tech/). Copy its pooled connection string. The backend uses psycopg 3, so make sure the URL begins with `postgresql+psycopg://` (change Neon's `postgresql://` prefix if needed) and includes `sslmode=require`.
3. In Render, choose **New → Blueprint**, select this repository, and apply the root `render.yaml`. Provide the Neon connection string for `DATABASE_URL`; Render generates `JWT_SECRET`. Set temporary values for `FRONTEND_ORIGINS` and `FRONTEND_URL` if you have not deployed Vercel yet. Set `GOOGLE_CLIENT_ID` to the OAuth 2.0 Web client ID described below. For Gmail recovery and admin invitation emails, set `SMTP_HOST=smtp.gmail.com`, `SMTP_PORT=587`, `SMTP_USER` to the sending Gmail address, `SMTP_PASSWORD` to a Google App Password, `SMTP_FROM` to the sender name/address, and keep `SMTP_TLS=true`. Google App Passwords require 2-Step Verification. Keep all SMTP credentials in Render, not in Vercel or source control. Leave optional scraper API keys blank unless you have them.
4. After the Render service deploys, copy its `https://...onrender.com` URL. In Vercel, import the same repository with the project root as the **Root Directory**, and set `VITE_API_BASE_URL` to that Render URL (origin only, no trailing slash and no `/api`). Set `VITE_GOOGLE_CLIENT_ID` to the same Google OAuth Web client ID configured on Render. Vercel uses `npm run build` and `dist` from `vercel.json`.
5. Deploy the Vercel project. Copy its production origin (for example, `https://your-project.vercel.app`) into the Render service's `FRONTEND_ORIGINS` and `FRONTEND_URL` variables. Use comma-separated exact origins in `FRONTEND_ORIGINS` if you have more than one production domain. Save and redeploy the Render service.
6. Confirm `https://<your-render-service>.onrender.com/api/health` returns `{"status":"ok"}`, then open the Vercel site and complete the one-time administrator setup.

Set `VITE_API_BASE_URL` in Vercel's project environment variables for Production (and Preview/Development if needed); frontend variables are embedded at build time, so redeploy after changing it. Keep `DATABASE_URL`, `JWT_SECRET`, SMTP credentials, and scraper API keys only in Render's environment settings—never in Vercel or committed files.

For Google Sign-In, create a Google OAuth 2.0 **Web application** client. Add the deployed Vercel origin (and local `http://localhost:5173` for development) to its **Authorized JavaScript origins**. Use its client ID for both Render's `GOOGLE_CLIENT_ID` and Vercel's `VITE_GOOGLE_CLIENT_ID`; these settings must match. Google Sign-In only authenticates existing administrator accounts. An invited admin can create an email/password account first and then link Google by signing in with the same verified email. New Google identities cannot create admin accounts without approval and an invitation.

### Free-tier limits to expect

- **Neon Free:** 100 compute-hours and 1 GB database storage per project, 5 GB public network transfer per project, and scale-to-zero after five idle minutes. It suits testing, not production guarantees.
- **Render Free web service:** sleeps after 15 minutes idle, has 750 free instance-hours per workspace/month, and has ephemeral filesystems. This is why the in-process scraper schedule is best-effort and proof uploads are not durable.
- **Render Cron:** not included in this strict-$0 configuration; Render's current minimum is $1/month per Cron service plus run-time usage. Add a Render Cron service only if you accept that charge.

## Frontend

Install frontend dependencies once:

```powershell
npm install
```

## Run the app

After setup, start the backend and frontend in two separate PowerShell terminals each time you want to use the app. Make sure PostgreSQL is running first.

In Terminal 1, from the project root:

```powershell
Set-Location backend
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --reload --env-file .env
```

In Terminal 2, from the project root:

```powershell
npm run dev
```

Open the local URL printed by Vite (usually `http://localhost:5173`). Keep both terminals running while using the app. The frontend connects to the API at `http://localhost:8000` through the Vite proxy. Set `VITE_API_BASE_URL` to use a different API origin.

## FastAPI and PostgreSQL backend

Create a PostgreSQL database named `bidtitans`, then from `backend`:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Set `DATABASE_URL` and replace `JWT_SECRET` in `backend\.env` with a secret of at least 32 characters. Start the API from the `backend` directory:

```powershell
uvicorn app.main:app --reload --env-file .env
```

The first administrator is created from the one-time setup link on the login screen. Public first-admin setup closes after the first account exists. Later admins can request access, which an existing administrator must approve, or receive a direct single-use invitation. Invitations expire after seven days; approved requests and direct invitations send an email when SMTP is configured, and the admin access page lets an administrator copy the link if delivery is unavailable. Admins can sign in with email/password or Google Sign-In; Google accounts are linked only after Google verifies the email matches an existing admin account. Password recovery links expire after 30 minutes and are emailed using the configured SMTP service. Seed job listings are added to an empty database. Passwords are stored as scrypt hashes, and sessions use signed bearer tokens.

The API persists jobs, allocations, bidder profiles, application statuses, cannot-apply notes, proof images, proof decisions, and resume-download timestamps. The bidder jobs list defaults to the Not applied queue and stays there when jobs are updated. Bidders can select multiple assigned jobs, mark them as cannot apply, and save an optional shared reason that is visible with the status. Application proof can be uploaded, dropped, or pasted from the clipboard; saving proof records optional resume document ID and notes and marks the job as applied. Admins can see whether and when a resume download was initiated in Proof review. Proof uploads are stored in the configured `UPLOAD_DIR` (default: `backend\uploads`); mount persistent storage there in deployment.

The scraper normalizes public listings from Greenhouse, Lever, Ashby, Workable, SmartRecruiters, Recruitee, Adzuna, Jooble, Remotive, RemoteOK, Arbeitnow, Himalayas, and We Work Remotely RSS, in addition to the existing Jaabz, Hiring Cafe, Careerjet, Workday, Jobvite, and iCIMS sources. Add company-board slugs to `backend\config\job_boards.json` under the matching provider key; the admin form also accepts up to 20 public employer board URLs. Full-stack role filtering is applied across sources: explicit full-stack titles are accepted, while general software/web developer titles need both frontend and backend evidence in the description. Admins can filter a scrape by location, explicit work arrangement (remote, hybrid, or on-site), and posting age (24 hours, 7 days, or 30 days); Adzuna can also use an optional two-letter country code to select its country-specific API. Results include location, remote status, description, source ID, and posted date. Listings are deduplicated by apply URL or normalized company/title and scheduled refreshes update records and mark missing records expired without changing application status.

Configure `JOOBLE_API_KEY`, `ADZUNA_APP_ID`, `ADZUNA_APP_KEY`, and any existing `CAREERJET_API_KEY` in `backend\.env` for optional API sources. `ADZUNA_COUNTRY` defaults to `us`. Set `JOB_REFRESH_INTERVAL_MINUTES` (default `360`; `0` disables scheduled refresh), `JOB_REFRESH_KEYWORDS`, `JOB_SCRAPE_MAX_RETRIES`, `JOB_SCRAPE_RETRY_DELAY_SECONDS`, and `JOB_SCRAPE_TIMEOUT_SECONDS` to tune refreshes and request handling. Credentials remain backend-only. Public-source requests use bounded retries and respect `robots.txt` where applicable. LinkedIn and Indeed are not fetch targets.

The broad keyword search uses public aggregators, not a global index of every employer. ATS platforms do not expose one public directory covering all companies, so add company slugs to the board config or employer board URLs in the admin scrape form for direct ATS coverage. The scraper does not bypass login pages, robots rules, or bot protections.

Admins can also use **Add job links** to submit up to 50 public HTTPS job-page URLs in one batch. The importer checks each host's `robots.txt`, reads `JobPosting` JSON-LD or supported SmartRecruiters metadata, and uses the permitted public Greenhouse job-board API for Greenhouse links, including `embed/job_app` links. It waits between page requests, retries transient HTTP 429 responses using the configured bounded retry settings, blocks non-public hosts, and skips later links on a host if its 403 or 429 persists while continuing with unrelated hosts. Pages without supported structured data are reported as individual failures. Successfully imported listings appear in **Scrape and allocate** with source `Manual` and can be assigned like other jobs; duplicates are reported rather than re-added.

Administrators invite bidders from the Bidders page by entering the bidder's name, email, password, and profile. BidTitans creates a private, single-use invitation link that administrators can retrieve from the Bidders page and share; bidders use it to activate their account and sign in with the password provided separately by the administrator. Passwords are stored as hashes. Links expire after seven days, and replacing an invitation invalidates the previous link and password. For existing bidder accounts, the Bidders page shows a copyable link to the normal sign-in page and leaves their current password unchanged. Administrators can delete bidder accounts; assigned jobs are unassigned while their records are preserved. New bidder profiles require a resume headline, a professional summary, and at least one skill. Experience and education should reflect verified bidder details and can be left blank when not applicable; resume generation no longer inserts default employers or degrees. Existing saved profile data is not changed automatically.

The profile editor can extract text from PDF, DOCX, and TXT resumes in the administrator's browser (up to 10 MB; PDFs are limited to 100 pages). The resume file itself is not uploaded or stored. Recognizable name, contact details, headline, location, summary, skills, work history, education, and languages are prefilled for review; fields that cannot be identified remain unchanged. The assigned bidder login email and optional demographic/work-authorization fields are not inferred from the resume. Scanned PDFs are not OCR-processed. Extracted text and profile fields are saved only when the administrator saves the profile.
