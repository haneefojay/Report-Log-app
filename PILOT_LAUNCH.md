# Pilot and launch runbook

Use this runbook to launch the closed-test feedback service. It does not require a custom domain before the first FastAPI Cloud deployment; use the HTTPS URL FastAPI Cloud provides, then replace it with a custom domain later if desired.

## Before creating the FastAPI Cloud service

1. Choose a primary manager, backup reviewer, and backup person who can access Supabase. Record a retention period for reports and attachments.
2. Add the real internal emails to the production values of `APP_MANAGEMENT_EMAIL_ALLOWLIST`. Include the initial managers in `APP_INITIAL_MANAGER_EMAILS`.
3. Copy the tester introduction below into the channel you will use for the closed test. Replace the placeholder URL only after the service is live.
4. Review the public reporting and privacy page locally at `/report/help`. Change wording only if it conflicts with the approved privacy or retention decision.
5. Keep the production Supabase service-role key and application session secret in a password manager or hosting secret manager, never in Git.

## Deploy when FastAPI Cloud is ready

Follow the production deployment checklist in [OPERATIONS.md](OPERATIONS.md), substituting the HTTPS URL supplied by FastAPI Cloud for `https://feedback.example.com`.

After FastAPI Cloud gives you the final service URL:

1. Set `APP_PUBLIC_URL` to that HTTPS URL and `APP_ALLOWED_HOSTS` to its hostname.
2. Add `<service-url>/manage/auth/callback` to Supabase Auth URL Configuration and set the Site URL to the service URL.
3. Set `APP_ENVIRONMENT=production`, the Supabase URL, the server-only service-role key, a unique 32+ character session secret, and the two internal-email variables.
4. Apply every migration in `supabase/migrations/` to the production Supabase project in filename order. Confirm `report-attachments` is private.
5. Deploy with the host's documented FastAPI/ASGI command using `uv sync --locked`.
6. Confirm `GET /health` and `GET /ready` return HTTP 200 from the deployed URL.
7. Sign in as a manager before sharing the public URL. Submit one harmless report with a small test attachment, open it internally, add a note, and check the attachment opens. Follow the agreed retention procedure for the test report.

## Tester introduction

> Please use this form whenever you notice a bug, unexpected behaviour, suggestion, or anything else that would help us improve the app during closed testing: **<REPORT_URL>**
>
> A short description is enough. If it helps, include what you expected to happen, where you were in the app, and a screenshot or brief screen recording. You can attach up to 5 images, videos, or PDFs, up to 25 MB each.
>
> Please do not include passwords, access codes, payment details, or private customer information. After sending your report, keep the reference shown on the confirmation page.

## First-week routine

1. Review new reports at least once each business day and move each one from New to Reviewing, In Progress, or a documented final state.
2. Monitor `/health`, `/ready`, and host error logs daily. Investigate report submission or attachment failures without putting report text or attachment URLs in monitoring tools.
3. Record the time of first review for a small sample of reports. At the end of the first week, review completion rate, time to first review, unresolved reports, duplicate volume, and any feedback that stayed in chat instead of using the form.
4. Log extension requests separately. Only make a change during closed testing when it fixes a collection, privacy, access, or traceability blocker.

## Launch gate

Do not share the tester URL until every item in the release gate in [OPERATIONS.md](OPERATIONS.md) is complete, including mobile browser testing, backup/restore evidence, monitoring, and named owners.
