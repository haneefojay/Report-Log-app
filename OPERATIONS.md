# Operations guide

How to deploy and run a Report Log instance: configuration, Supabase, email, security controls, monitoring and backups.

## Production deployment checklist

1. Use a managed ASGI host with HTTPS, encrypted environment variables, health checks and application logs (the reference deployment runs on FastAPI Cloud).
2. Set these environment variables in the host's secret manager; never commit them:

   ```env
   APP_ENVIRONMENT=production
   APP_SESSION_SECRET=<at-least-32-random-characters>
   APP_PUBLIC_URL=https://feedback.example.com
   APP_ALLOWED_HOSTS=feedback.example.com
   APP_ADMINISTRATOR_EMAIL=you@example.com
   APP_SIGNUP_MODE=open            # or invite_only
   SUPABASE_URL=https://<project-ref>.supabase.co
   SUPABASE_SERVICE_ROLE_KEY=<server-only-key>
   ```

   Production startup fails fast if the session secret, administrator email or HTTPS public URL is missing.
3. Apply every SQL file in `supabase/migrations/` in filename order (Supabase SQL editor, `supabase db push`, or `psql`). Confirm the `report-attachments` bucket exists and is **private**.
4. In Supabase **Authentication → URL Configuration**, set the Site URL to `APP_PUBLIC_URL` and add `https://feedback.example.com/manage/auth/callback` as a redirect URL.
5. Configure email delivery (next section) before you invite anyone.
6. Install with `uv sync --locked` and run the ASGI app on the host-provided port, for example:

   ```bash
   uv run uvicorn app.main:app --host 0.0.0.0 --port 8000
   ```

7. Confirm `GET /health` and `GET /ready` return HTTP 200. `/ready` reports whether Supabase and the workspace are configured without exposing credentials or data.
8. Sign in as the administrator, create an organization and project, submit a harmless report through its intake link with a small attachment, open it in the queue, add a note and open the attachment.

## Email delivery

Sign-in uses Supabase Auth magic links. Supabase's built-in email sender is meant for development: it is heavily rate-limited and may only deliver to members of your Supabase team. For any instance other people use, configure custom SMTP:

1. Create an account with a transactional email provider (for example Resend, Postmark or Amazon SES) and verify a sending domain.
2. In Supabase **Authentication → Emails → SMTP Settings**, enable custom SMTP with the provider's host, port, username and API key.
3. Raise the email rate limit under **Authentication → Rate Limits** to suit your expected sign-ups.
4. Send yourself a magic link from `/manage/login` and confirm it arrives and signs you in.

No application change is needed; the app only asks Supabase to send the link.

## Running a public demo

If you share an instance publicly, keep abuse and storage costs bounded:

```env
APP_DEMO_MODE=true                 # banner: public demo, don't submit sensitive data
MAX_ATTACHMENTS_PER_REPORT=3
MAX_ATTACHMENT_BYTES=5242880       # 5 MB per file
MAX_REPORT_ATTACHMENT_BYTES=10485760
PUBLIC_SUBMISSION_RATE_LIMIT=5
MANAGEMENT_LOGIN_RATE_LIMIT=3
```

Also watch Supabase usage (database size, Storage, egress, monthly active users) on the project dashboard, and decide how long demo data is kept.

## Security controls in the application

- Production sessions are HTTPS-only, signed, eight-hour and SameSite=Lax.
- Production requests are restricted to `APP_ALLOWED_HOSTS`.
- Browser responses carry a CSP with per-request script nonces (no `unsafe-eval`, no third-party scripts), `nosniff`, anti-framing, referrer, permissions and production HSTS headers.
- Every state-changing form requires a session-bound CSRF token.
- Organization edits are bound to the organization on screen; only Owners (or the platform administrator) can grant or change the Owner role.
- Public report submission and magic-link requests are rate-limited per process. Add an edge/WAF limit in production, because per-process limits do not coordinate across replicas.
- The browser has no direct database or Storage privileges. All database access goes through `SECURITY DEFINER` functions granted only to `service_role`. Attachments open through signed URLs that expire after five minutes, issued only after an authorization check.
- CORS is not enabled; the application is same-origin.

## Monitoring

Alert the instance owner when either condition lasts five minutes:

- `/health` is unavailable or returns non-200;
- `/ready` returns non-200 after a deployment or configuration change.

Logs should contain request IDs and error details only, never report descriptions, contact details, Supabase keys, magic-link tokens or signed URLs.

## Backups, retention and restore

The application does not delete reports or files automatically. Decide on a retention period for reports and attachments before collecting real data.

1. Enable the strongest backup/PITR option available on your Supabase plan.
2. Keep a periodic, access-controlled database export plus an inventory of the private attachment bucket. Database backups preserve attachment metadata but do **not** restore Storage objects deleted after the backup point.
3. Rehearse a restore at least once: restore a harmless sample report, its `report_history` rows and one attachment into a non-production Supabase project.
4. During an incident, preserve evidence, restore into a non-production environment first, validate report/history/attachment relationships, then change production data.
