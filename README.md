# Feedback & Issue Tracker

A small FastAPI application for collecting and managing closed-test feedback. Its scope is deliberately limited to **Collect → Organise → Track → Resolve**.

The product decisions are recorded in [PRD.md](PRD.md); the delivery sequence is in [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md).
Deployment, monitoring, backup, and reviewer procedures are in [OPERATIONS.md](OPERATIONS.md).
The tester message, pilot routine, and deployment hand-off are in [PILOT_LAUNCH.md](PILOT_LAUNCH.md).

## Current status

This repository now contains the public report flow at `/report` and the internal management workspace:

- `/manage/login` — allowlisted passwordless magic-link sign-in;
- `/manage/reports` — counts, search, status/type filters, and report queue;
- `/manage/reports/{reference}` — report context, private attachments, immutable history, and manager-only lifecycle actions.

Without Supabase credentials, development mode uses an in-memory data and attachment store so the public flow can be explored safely. That data disappears on restart. Production configuration requires Supabase and uses the private bucket plus the transactional report-submission RPC.

## Local setup

1. Install Python 3.12 and [uv](https://docs.astral.sh/uv/).
2. Copy `.env.example` to `.env` and set production values only in your secret manager or local `.env` file.
3. Install the locked dependencies:

   ```powershell
   uv sync
   ```

4. Start the development server:

   ```powershell
   uv run fastapi dev
   ```

5. Confirm `http://127.0.0.1:8000/health` returns a healthy JSON response.

## Quality checks

```powershell
uv run ruff check .
uv run ruff format --check .
uv run pytest
```

## Supabase setup

Create separate development and production Supabase projects. Run the SQL migration in `supabase/migrations/` against the development project before connecting the app to it. The migration creates all v1 tables, enables Row Level Security, creates a private `report-attachments` bucket, and deliberately creates **no** direct browser policies. The FastAPI server is the only v1 data/storage client.

Never expose `SUPABASE_SERVICE_ROLE_KEY` to a browser, commit it to the repository, or include it in logs.

## Enabling the internal workspace

1. Apply `supabase/migrations/20260815100000_add_management_rpcs.sql`, then `supabase/migrations/20260815160000_add_secure_access_directory.sql`. They add server-only management and access-directory functions, granted only to `service_role`.
2. In Supabase **Authentication → URL Configuration**, add this exact redirect URL for each environment:

   ```text
   http://127.0.0.1:8000/manage/auth/callback
   ```

   Use the deployed HTTPS equivalent in production.
3. Add the following to `.env`, using the real, lower-case email address of the single administrator:

   ```env
   APP_PUBLIC_URL=http://127.0.0.1:8000
   APP_ADMINISTRATOR_EMAIL=admin@example.com
   ```

   The administrator email is the only value that remains in the environment. It can sign in as a manager and is the only account permitted to manage the directory. Remove the legacy `APP_MANAGEMENT_EMAIL_ALLOWLIST` and `APP_INITIAL_MANAGER_EMAILS` values once the migration is live.
4. Restart the server, visit `http://127.0.0.1:8000/manage/login`, and sign in using the administrator email. Open **Access directory** to add internal reviewers and tester roster records. Internal records control magic-link eligibility and can be Viewer or Manager; tester records are private roster data and do not add a login requirement to the public report form.
5. Confirm the user record with:

   ```sql
   select email, role, active, created_at
   from public.internal_users
   order by created_at;
   ```

The default Supabase magic-link template works with the browser callback. For an optional server-side email-template callback later, the app also accepts Supabase `token_hash` links at `/manage/auth/callback`.

## Before production

- Set `APP_ENVIRONMENT=production` and a strong `APP_SESSION_SECRET`.
- Configure the real Supabase URL and service-role key in the hosting provider's secret manager.
- Apply and verify the migration in production.
- Configure backups/PITR, private attachment retention, monitoring, and the restore procedure described in the implementation plan.
