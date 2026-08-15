# Operations guide

This guide covers the small set of operational activities needed to run the Feedback & Issue Tracker safely during closed testing. It deliberately does not introduce ticketing, on-call, or planning processes.

## Production deployment checklist

1. Use a managed ASGI host with HTTPS, encrypted environment variables, health checks, and application logs.
2. Set these environment variables in the host secret manager; never commit them:

   ```env
   APP_ENVIRONMENT=production
   APP_SESSION_SECRET=<at-least-32-random-characters>
   APP_PUBLIC_URL=https://feedback.example.com
   APP_ALLOWED_HOSTS=feedback.example.com
   SUPABASE_URL=https://<project-ref>.supabase.co
   SUPABASE_SERVICE_ROLE_KEY=sb_secret_<server-only-key>
   APP_MANAGEMENT_EMAIL_ALLOWLIST=manager@example.com,viewer@example.com
   APP_INITIAL_MANAGER_EMAILS=manager@example.com
   ```

3. Apply every SQL file in `supabase/migrations/` in filename order. Confirm the private `report-attachments` bucket exists and is not public.
4. In Supabase Auth, enable Email and allowlist `https://feedback.example.com/manage/auth/callback` as a redirect URL.
5. Build with `uv sync --locked` and run the ASGI application with the host-provided port, for example:

   ```powershell
   uv run uvicorn app.main:app --host 0.0.0.0 --port 8000
   ```

6. Confirm `/health` returns HTTP 200 and `/ready` returns HTTP 200. `/ready` checks application configuration; it intentionally does not expose credentials or report data.
7. Sign in as a manager, submit one harmless report, open it internally, add a note, and open a test attachment. Delete the test record only under the agreed retention procedure.

## Security controls in the application

- Production sessions are HTTPS-only, signed, eight-hour, and SameSite=Lax.
- Production requests are restricted to `APP_ALLOWED_HOSTS`.
- Browser responses receive CSP with per-request script nonces, `nosniff`, anti-framing, referrer, permissions, and production HSTS headers.
- Manager updates and logout require a session-bound CSRF token.
- Public report submission and management magic-link requests are independently rate-limited per process. Configure an edge/WAF limit as the production control because per-process limits do not coordinate across replicas.
- The browser has no direct database or Storage write privileges. Viewable attachments are previewed through short-lived signed URLs only after an internal authorisation check; the separate Download action creates a download-oriented signed URL. Both expire after five minutes.
- Do not enable broad CORS. The application is intentionally same-origin in v1.

## Monitoring and review

Configure the host to alert the named primary and backup owner when either condition persists for five minutes:

- `/health` is unavailable or returns a non-200 response;
- `/ready` returns a non-200 response after deployment or a configuration change.

Review application errors daily during closed testing. Logs must contain request IDs and error details only—never report descriptions, contact details, Supabase keys, magic-link tokens, or signed URLs.

Review the report queue at least once each business day. New reports should move to Reviewing, In Progress, or a documented final/disposition state. A resolution note is required before Resolved or Closed. Mark duplicates by linking the canonical reference; do not delete the duplicate report.

## Backup, retention, and restore drill

Before sharing the tester URL, the service owner must record an approved retention period for reports and attachments. This application does not automatically delete records or files.

1. Enable the strongest backup/PITR option available on the selected Supabase plan and record the recovery owner.
2. Keep a periodic, access-controlled database export and a matching inventory/export plan for the private attachment bucket. Supabase database backups preserve attachment metadata but do **not** restore Storage objects that were deleted after the backup point.
3. At least once before launch, restore a harmless sample report, its `report_history` entries, and one attachment into a non-production Supabase project.
4. Record the restoration date, responsible person, elapsed time, source backup point, and any gaps. Do not use production reports for ad-hoc restore testing without approval.
5. On an actual incident, preserve the affected evidence, notify the owner, restore first into a non-production environment where possible, validate report/history/attachment relationships, then obtain approval before changing production data.

## Release gate

Do not distribute the public URL until all are true:

- mobile public reporting has been tested on representative iOS Safari and Android Chrome devices;
- manager and viewer access have been tested with real allowlisted accounts;
- unauthorised management access and direct attachment access have been rejected;
- the backup/restore drill has been recorded;
- health monitoring and owners are configured;
- the privacy notice, attachment limits, and retention period are published.
