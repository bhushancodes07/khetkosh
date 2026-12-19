# Supabase setup for Khetkosh (beginner guide)

This project now uses **Supabase PostgreSQL as its only application database** through FastAPI and SQLAlchemy. There is no SQLite fallback. The backend refuses to start when it cannot connect to PostgreSQL or when the Alembic schema has not been applied. I could not verify a live Supabase connection because this workspace does not contain a Supabase project URL, database password, or `DATABASE_URL`.

## What the database stores

The first Alembic migration creates these tables and relationships:

- Accounts and profiles: `users`, `farmers`, `agents`, `industries`.
- Marketplace: `residue_types`, `residue_listings`, `industry_requirements`, `orders`, `order_items`, `pickups`, `vehicles`, `payments`, `farmer_passes`, `notifications`.
- Voice and provider data: `calls`, `call_transcripts`, and `telephony_events`.

Primary keys are UUIDs; related records use foreign keys and delete rules. Farmer emails and consented/registered normalized mobile numbers have uniqueness checks. An AI intake creates a farmer lead only after confirmation and consent, links to a farmer with the same normalized phone when one exists, creates a pending-verification residue listing, and stores the call-to-listing relationship. A unique source call prevents duplicate listings when a save is retried.

Transcript text is written only if consent is recorded. Raw audio is not stored. A phone number from a voice call is saved only when a number was provided and follow-up consent was granted. An intake without a phone cannot be reliably matched to an existing person; the backend creates a pending farmer record and still prevents duplicate listings for that same call.

## 1. Create a Supabase project

1. Visit [supabase.com/dashboard](https://supabase.com/dashboard) and sign in or create an account.
2. Select **New project** and choose an organization.
3. Give the project a name such as **Khetkosh**. Choose a database password and save it in a password manager; it is different from your Google/Gemini key and Supabase account password.
4. Choose the region closest to your backend hosting and create the project. Wait for provisioning to finish.
5. Do not send the database password, connection URL, or credentials in chat or commit them to source control.

## 2. Find the Project URL

1. Open the new project in the Supabase dashboard.
2. Go to **Project Settings → API** (in some dashboard versions, **Project Settings → Data API**).
3. Copy the **Project URL**. It looks like `https://abcdefghijklmnopqrst.supabase.co`.
4. This is safe as a server-side configuration value, but it does not replace the database connection string. Put it in `SUPABASE_PROJECT_URL` if you want to keep it for reference; this backend does not need the URL to connect to PostgreSQL.

## 3. Find the PostgreSQL connection string

1. In your project, choose **Connect** (near the top of the project page) or **Project Settings → Database → Connection string**.
2. Select the connection string for a **URI**.
3. For this FastAPI app, prefer **Session pooler** for a long-running backend, or the direct connection when your deployment platform has IPv6 connectivity. The Supabase transaction pooler is also supported by the driver settings here; it does not support prepared statements, which is why the backend disables psycopg's automatic prepared statements.
4. Select the PostgreSQL version/format if prompted and copy the URI. It contains placeholders for the database password. **Do not copy an `sb_secret_...`/service-role API key into `DATABASE_URL`; that key is not a PostgreSQL password.**
5. If you have lost the database password, use **Project Settings → Database → Reset database password**, set a new strong password, and update the connection string.

Connection strings commonly look like either:

- Direct/session connection: `postgresql://postgres:YOUR_PASSWORD@db.PROJECT_REF.supabase.co:5432/postgres?sslmode=require`
- Pooler connection: `postgresql://postgres.PROJECT_REF:YOUR_PASSWORD@aws-0-REGION.pooler.supabase.com:6543/postgres?sslmode=require`

Use the exact hostname, port, username, and database name Supabase displays for your own project. Do not use the example placeholders literally. The project reference is part of the pooler username. Keep `sslmode=require`. If the password contains reserved URL characters (such as `@`, `/`, `:`, or `#`), percent-encode the password part of the URL; Supabase's dashboard-generated URI normally does this for you.

## 4. Configure the backend `.env`

1. In the repository root, copy `.env.example` to a new file named `.env`.
2. Open `.env` locally. Set `DATABASE_URL` to the PostgreSQL URI copied above. Set `SUPABASE_PROJECT_URL` and `SUPABASE_URL` to your Project URL. Replace `SECRET_KEY` with a random string of at least 32 characters.
3. To enable residue image uploads, create a Storage bucket named `residue-images` in Supabase and make it public so marketplace image URLs can be viewed. Set `SUPABASE_SERVICE_ROLE_KEY` to the server-only service role key and `SUPABASE_RESIDUE_BUCKET=residue-images`. Never put the service role key in browser code.
4. Set `GEMINI_API_KEY` from [Google AI Studio](https://aistudio.google.com/app/apikey) if you also want Gemini voice calls. Supabase setup does not create a Gemini key.
5. Keep `.env` only on your computer/server. It is ignored by `.gitignore`. Never paste secrets into `index.html`, `voice-agent.js`, a public GitHub repository, or browser developer tools.
6. A simple way to make a signing secret in PowerShell is `py -c "import secrets; print(secrets.token_urlsafe(48))"`. Copy the output directly into `SECRET_KEY` in your local `.env`.
7. Configure `VOICE_ALLOWED_ORIGINS` with the exact address serving the website, such as `http://127.0.0.1:5500` for local testing.

The relevant variables are:

- `DATABASE_URL` — required PostgreSQL URI; the backend rejects SQLite or a missing value.
- `SECRET_KEY` — required random signing key for 12-hour application access tokens.
- `GEMINI_API_KEY` — required only to start a Gemini Live voice session.
- `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, and `SUPABASE_RESIDUE_BUCKET` ??? required for server-side residue image uploads; keep the service role key private.
- `SUPABASE_PROJECT_URL` — optional informational project URL; DB access uses `DATABASE_URL`.
- `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, and `DB_CONNECT_TIMEOUT_SECONDS` — backend SQLAlchemy connection pool controls.

## 5. Install and run Alembic migrations

Open PowerShell in the repository folder and run:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt
alembic -c backend\alembic.ini upgrade head
```

If `.venv` already exists, just activate it and install requirements. Alembic reads `DATABASE_URL` from `.env` and creates the schema. The migration is additive and uses SQLAlchemy's `checkfirst` behavior: it creates missing application tables and indexes and does not drop existing user data. It enables and forces Row Level Security (RLS) with owner-specific policies. Migration downgrade is deliberately a no-op to avoid accidentally deleting farmer, call, or payment records.

Then start the API:

```powershell
uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000
```

A successful startup verifies the PostgreSQL connection and Alembic head. If the password is wrong, the network/region is unavailable, or migrations have not run, startup fails instead of silently switching to local storage. `/health` confirms the app started with the PostgreSQL service; it is not shown as healthy unless startup checks passed.

## 6. Verify tables were created

In the Supabase dashboard:

1. Open **Table Editor**. You should see tables such as `users`, `farmers`, `residue_listings`, `calls`, and `call_transcripts` in the `public` schema.
2. Or open **SQL Editor**, create a query, and run:

```sql
select table_name
from information_schema.tables
where table_schema = 'public'
order by table_name;
```

Check that `alembic_version` contains `20261218_0001`:

```sql
select version_num from public.alembic_version;
```

The backend also exposes `GET http://127.0.0.1:8000/health` after successful DB startup. If needed, use `alembic -c backend/alembic.ini current` from the repository root to see the migration revision.

## 7. Register a farmer and inspect voice-call records

The backend provides a first-party authenticated farmer-registration endpoint; it hashes passwords with Argon2 and saves a `users` row and linked `farmers` row in one transaction.

Example request in PowerShell (replace values locally; this is test personal data):

```powershell
$body = @{
  email = 'farmer@example.test'
  password = 'a-long-test-password-123'
  full_name = 'Example Farmer'
  mobile_number = '+919876543210'
  village = 'Example Village'
  district = 'Nashik'
  state = 'Maharashtra'
  preferred_language = 'mr'
  contact_consent = $false
} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8000/api/auth/register/farmer' -ContentType 'application/json' -Body $body
```

A successful response contains an access token and farmer UUID. Save the token securely; do not share it. Sign-in is `POST /api/auth/login`; `GET /api/auth/me` accepts `Authorization: Bearer <access_token>`. Duplicate email/mobile registrations return HTTP 409.

After a voice caller explicitly confirms the read-back and the user presses **Confirm & Save**, inspect Supabase **Table Editor → farmers**, **residue_listings**, and **calls**. The resulting listing has `source = 'ai_voice_call'`, `status = 'pending_verification'`, a `farmer_id`, and a unique `source_call_id`. Call history is `GET /api/voice/history` with `Authorization: Bearer <VOICE_ADMIN_TOKEN>`; it is not public. Transcript entries appear in `call_transcripts` only when transcript consent was given.

Useful verification queries (the Table Editor / SQL Editor runs as a privileged dashboard user):

```sql
select id, full_name, village, district, state, registration_source, registration_status, created_at
from public.farmers order by created_at desc limit 20;

select id, farmer_id, residue_type_id, crop_type, quantity, quantity_unit, source, status, source_call_id, created_at
from public.residue_listings order by created_at desc limit 20;

select id, farmer_id, channel, selected_language, started_at, ended_at, status, confirmation_status, transcript_consent
from public.calls order by started_at desc limit 20;

select call_id, sequence_number, speaker, content, created_at
from public.call_transcripts order by call_id, sequence_number;
```

## Security and RLS notes

The migration enables and forces RLS on all application tables. Policies use transaction-local `app.user_id` and `app.user_role` values. FastAPI validates its signed bearer token and installs the user's identity in the database transaction before account/profile reads. Trusted server repository sessions use a `service` context. Keep the PostgreSQL connection string server-side: the FastAPI backend is the data-access boundary; do not connect the website directly with a database password or service-role key. Direct dashboard SQL uses Supabase's privileged role and can inspect protected records, so restrict dashboard membership and protect database credentials. Production deployments should use a least-privilege database role with the permissions required for migrations and runtime; never expose that role to browsers.

## Existing local SQLite file

An ignored historical development file at `data/khetkosh_voice.sqlite3` contains five unconfirmed development call records and zero confirmed farmer submissions at the time of this change. It is **not read or used by the new application**. Keep it as a private archive until you decide it can be deleted; do not upload it to Git or copy it to Supabase automatically. If it later contains real submissions, export and review those records under the project's retention/consent policy before any deliberate import. New calls and registrations require Supabase PostgreSQL.

## What is not verified yet

No Supabase project credentials are configured in this workspace, so a connection, migration against a real Supabase project, registration round-trip, or voice intake round-trip cannot honestly be marked successful. Follow the steps above, then test with a project you control. Do not send the database URI, password, `SECRET_KEY`, or Gemini API key to anyone. Once credentials are installed locally, run the Alembic upgrade and API test, then inspect the created rows in Supabase Table Editor.
