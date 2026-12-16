# Report Log

[![CI](https://github.com/haneefojay/Report-Log-app/actions/workflows/ci.yml/badge.svg)](https://github.com/haneefojay/Report-Log-app/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)

Open-source, multi-tenant bug reporting and tester feedback. Testers report without an account; your team triages evidence privately on an immutable audit trail. The scope is deliberately limited to **Collect → Organise → Track → Resolve**: no sprint boards, story points, or roadmaps.

**Live demo:** https://report-log-app.fastapicloud.dev. Create an organization, share its intake link, and watch reports arrive in your queue. Please don't submit anything sensitive.

![Report Log report queue](docs/screenshots/queue.png)

<table>
  <tr>
    <td width="68%"><img src="docs/screenshots/landing.png" alt="Report Log landing page"></td>
    <td width="32%"><img src="docs/screenshots/tester-form.png" alt="Account-free tester form on a phone"></td>
  </tr>
</table>

Built with FastAPI, Jinja templates and Tailwind CSS, on Supabase (Postgres, Auth and Storage). One Python service renders everything; there is no separate frontend build at runtime.

**Documentation**

- Deploying and running an instance (email, demo settings, security, backups): [OPERATIONS.md](OPERATIONS.md)
- Product scope: [PRODUCT.md](PRODUCT.md) · original requirements: [docs/PRD.md](docs/PRD.md)
- Visual system: [DESIGN.md](DESIGN.md)
- Contributing: [CONTRIBUTING.md](CONTRIBUTING.md) · security reports: [SECURITY.md](SECURITY.md)

Released under the [MIT License](LICENSE).

## What's in the app

| Route | Who | Purpose |
| --- | --- | --- |
| `/` | Public | Product landing page. |
| `/submit/{org}/{project}` | Testers | Per-project public report form (no account). Projects can switch public intake off. |
| `/report` | Testers | Shared form for reports that belong to no organization; they land in the administrator's **Unassigned reports** scope. |
| `/report/help` | Public | How reporting works, file limits, privacy. |
| `/manage/login` (`?mode=signup`) | Team | Passwordless magic-link sign-in / sign-up. |
| `/manage/onboarding` | New users | Create an organization and its first project. |
| `/manage/reports` | Members | Report queue: status counts, search, status/type/project filters, organization switcher. The administrator and legacy reviewers also get an **Unassigned reports** scope for `/report` submissions. |
| `/manage/reports/{reference}` | Members | Report detail: context, private attachments, history, and triage actions for Owners, Admins, and Managers. |
| `/manage/organization` | Members | Organization profile, projects and intake links, members and roles (editable by Owners and Admins; only Owners can grant or change the Owner role). |
| `/manage/tenants` | Administrator | Platform admin: every organization on the deployment. |
| `/manage/access` | Administrator | Legacy access directory for internal reviewers and the tester roster. |

Without Supabase credentials, development mode uses an in-memory data and attachment store so the public flow can be explored safely. That data disappears on restart. Production requires Supabase and uses the private bucket plus server-only database functions.

## Local setup

1. Install Python 3.12 and [uv](https://docs.astral.sh/uv/).
2. Copy `.env.example` to `.env`. Keep production values in your secret manager.
3. Install the locked dependencies and start the development server:

   ```bash
   uv sync
   uv run fastapi dev
   ```

4. Open `http://127.0.0.1:8000/` and confirm `http://127.0.0.1:8000/health` returns healthy JSON.

## Configuration

| Variable | Purpose |
| --- | --- |
| `APP_ENVIRONMENT` | `development`, `test`, or `production`. |
| `APP_DEMO_MODE` | `true` shows a "public demo, don't submit sensitive data" banner on every page. |
| `APP_SIGNUP_MODE` | `open` (default): anyone can request a magic link and create an organization. `invite_only`: only the administrator, active access-directory entries, and invited organization members can sign in. Self-serve accounts receive the global **Viewer** role; what they can do inside an organization comes from their organization role. |
| `APP_SESSION_SECRET` | At least 32 characters in production. |
| `APP_PUBLIC_URL` | Public base URL; used for magic-link redirects and intake links. HTTPS in production. |
| `APP_ALLOWED_HOSTS` | Comma-separated hosts accepted in production. |
| `APP_ADMINISTRATOR_EMAIL` | The single platform administrator. |
| `APP_SOURCE_URL` | Source repository linked from the landing page. |
| `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` | Server-only Supabase access. Never expose the service-role key to a browser or logs. |
| `MAX_ATTACHMENTS_PER_REPORT`, `MAX_ATTACHMENT_BYTES`, `MAX_REPORT_ATTACHMENT_BYTES` | Upload limits (shown to testers and on the landing page). |
| `PUBLIC_SUBMISSION_RATE_*`, `MANAGEMENT_LOGIN_RATE_*` | Per-process rate limits. Add an edge/WAF limit in production too. |

## Quality checks

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest
```

## Styles

Templates use Tailwind utility classes compiled ahead of time into `app/static/app.css`, which is committed, so the Python app needs no Node.js at runtime. After changing classes in `app/templates/**` or `app/static/src/app.css`, rebuild:

```bash
npm install
npm run build:css   # or: npm run watch:css
```

Design tokens (colours, type scale, spacing) live in `tailwind.config.js`.

## Supabase setup

Create separate development and production Supabase projects. Apply every file in `supabase/migrations/` in filename order:

1. `20260814231500_initial_schema.sql`: tables, Row Level Security, private `report-attachments` bucket.
2. `20260815010000_create_report_submission_rpc.sql`, `20260815013000_grant_report_submission_rpc_to_service_role.sql`, `20260815014500_run_report_submission_rpc_as_function_owner.sql`: transactional report submission.
3. `20260815100000_add_management_rpcs.sql`: queue, detail, and triage functions.
4. `20260815160000_add_secure_access_directory.sql`: access directory.
5. `20261115120000_add_multi_tenant_foundation.sql`: organizations, projects, memberships.
6. `20261201113000_add_tenant_management_rpcs.sql`: organization management functions.
7. `20261202230500_add_tenant_scoped_reports.sql`: organization-scoped submission and queue.
8. `20261216090000_harden_tenant_report_actions.sql`: per-organization triage permissions, same-organization duplicate links, and onboarding rollback.

All functions are granted only to `service_role`; there are deliberately no browser policies. The FastAPI server is the only data and storage client.

### Enabling the workspace

1. In Supabase **Authentication → URL Configuration**, add the callback for each environment, for example `http://127.0.0.1:8000/manage/auth/callback` (use the HTTPS equivalent in production).
2. Set `APP_PUBLIC_URL`, `APP_ADMINISTRATOR_EMAIL`, and `APP_SIGNUP_MODE` in `.env`, then restart.
3. Visit `/manage/login`, sign in as the administrator, and create an organization (or let users self-serve through `/signup` when sign-up is open).
4. Share each project's intake link (`/submit/{org}/{project}`) with testers.

The default Supabase magic-link template works with the browser callback. The app also accepts Supabase `token_hash` links at `/manage/auth/callback` for a server-side email template.

## Before production

- Set `APP_ENVIRONMENT=production`, a strong `APP_SESSION_SECRET`, an HTTPS `APP_PUBLIC_URL`, and `APP_ALLOWED_HOSTS`.
- Decide on `APP_SIGNUP_MODE` (`invite_only` for a closed group of testers).
- Configure the Supabase URL and service-role key in the hosting provider's secret manager.
- Apply and verify all migrations in production.
- Configure custom SMTP in Supabase Auth so magic links reach people outside your Supabase team.
- Set up backups, attachment retention and monitoring.

[OPERATIONS.md](OPERATIONS.md) walks through each step.
