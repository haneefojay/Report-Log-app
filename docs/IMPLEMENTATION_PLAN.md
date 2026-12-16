# Phased Implementation Plan: Feedback & Issue Tracker

**Companion document:** [PRD.md](PRD.md)  
**Delivery approach:** Build the smallest independently deployable FastAPI application that fulfils the v1 PRD. Phases are dependency-based rather than date-based; do not begin closed testing until the launch gate in Phase 5 passes.

## 1. Delivery principles

- Build only v1 scope. A report can be collected, found, reviewed, and resolved without implementing a task-management tool.
- Use server-rendered FastAPI templates and modest progressive enhancement; do not introduce a separate frontend application.
- Keep Supabase service credentials on the server. The browser never receives direct database or storage write access.
- Make every phase demonstrable and testable before adding the next capability.
- Keep each schema change in a reviewed, repeatable migration.

## 2. Recommended implementation order

| Phase | Outcome | Depends on |
| --- | --- | --- |
| 0. Decisions and environments | Agreed product operating rules and working hosted environments | PRD approval |
| 1. Foundation and data | Secure FastAPI skeleton and persistent data model | Phase 0 |
| 2. Public report flow | Testers can submit a report and optional evidence | Phase 1 |
| 3. Internal review flow | Managers can find, triage, and track reports | Phase 2 |
| 4. Hardening and operations | Secure, observable, recoverable release candidate | Phases 1–3 |
| 5. Pilot and launch | Validated closed-testing service is live | Phase 4 |

## 3. Phase 0 — Decisions and environments

### Objective

Resolve the small number of decisions that materially affect security, storage cost, and operations before application code is written.

### Tasks

1. Confirm v1 scope and record that priorities, assignments, comments, notifications, tester portals, and main-app integration remain out of scope.
2. Confirm expected tester count, typical attachment types, and the maximum acceptable screen-video size.
3. Confirm whether reports may contain sensitive, customer, or production data. Set a retention period for reports and attachments.
4. Select a Supabase region and create separate development and production projects.
5. Select a managed ASGI host, production URL/domain, and owner for the hosting and Supabase accounts.
6. Choose the internal-login allowlist: specific emails is the recommended initial default; a company email domain is suitable only if membership alone should grant access.
7. Name at least two internal managers, a backup reviewer, and the person accountable for restore testing.
8. Approve public attachment limits: 5 files/report, 25 MB/file, 75 MB/report, with JPEG, PNG, WebP, MP4, MOV, and PDF allowed.
9. Write a short public privacy notice and internal operating guide outline.

### Deliverables

- Environment/account register (without secrets).
- Approved retention and privacy decisions.
- Internal-user allowlist and management ownership.
- `.env.example` listing required configuration names only.
- A project README explaining local setup and the deployment boundary.

### Exit criteria

The team knows where development and production data will live, who may access management functions, and what testers are allowed to upload. No credentials are committed to the repository.

## 4. Phase 1 — Foundation and persistent data

### Objective

Establish a production-shaped FastAPI application with a secure data model before any end-user page is exposed.

### Tasks

1. Initialise the Python project with FastAPI, a production ASGI server, templating, validation, testing, and Supabase client dependencies.
2. Create the application layout: configuration, routes, templates, static assets, services, database/storage adapters, and tests.
3. Add environment-driven configuration with startup validation. Required secrets include Supabase URL/key(s), auth settings, allowed origins, session secret, and upload limits.
4. Create repeatable SQL migrations for:
   - controlled report type and lifecycle status values;
   - `reports`, `attachments`, `report_history`, and `internal_users`;
   - immutable report reference generation;
   - timestamps, indexes, foreign keys, and duplicate self-reference;
   - minimum audit/history constraints.
5. Configure Supabase Row Level Security so public/anonymous access cannot read reports, notes, or attachments. Keep storage bucket private.
6. Implement a small server-side service layer for report creation, history events, and secure storage access. It must be independently testable from HTTP routes.
7. Implement health/readiness endpoints appropriate for the host and structured error logging that excludes report body content and secrets.
8. Establish baseline automated checks: formatter/linter, unit tests, migration test, and dependency/security review cadence.

### Deliverables

- Runnable FastAPI service with a health endpoint.
- Development Supabase schema and private attachment bucket.
- Migration scripts and a documented local setup path.
- Configuration reference and test skeleton.

### Verification

- Applying migrations to an empty development database succeeds repeatedly.
- A database/service test creates a report, reference, and `created` history event atomically.
- Anonymous database access cannot select protected data.
- No service key appears in browser assets, source control, or test output.

### Exit criteria

The service can persist a report safely in development and the access model prevents accidental public data exposure.

## 5. Phase 2 — Public submission experience

### Objective

Deliver the complete low-friction tester path: report, optional context/evidence, acknowledgement, and recoverable failures.

### Tasks

1. Design and implement `/report` as a mobile-first server-rendered form. Before visual implementation, use the UI/UX Pro Max design-intelligence skill to select the form hierarchy, touch-target spacing, type scale, colour treatment, and accessibility conventions.
2. Implement the required description, optional type, additional notes, optional name/contact, attachment picker, and concise privacy notice.
3. Capture the permitted reporter context on submission: user-agent, derived browser/OS family, viewport dimensions, source, and UTC timestamp. Do not capture unique device identifiers or location.
4. Implement server-side validation for text, counts, extension/MIME/signature, per-file and per-report size limits. Reject executable and archive uploads.
5. Upload validated attachments through the server to the private bucket using generated object keys. Persist attachment metadata, not public URLs.
6. Make submission atomic where practical: if storage fails, keep form text in the response and show a retry path; users can remove a failed attachment and still submit.
7. Generate a unique, human-readable reference and render `/report/thanks/{reference}` after a successful submit.
8. Add server-side rate limiting to the submission route. Make CAPTCHA/Turnstile a configuration option; do not enable it until threat/abuse conditions warrant it.
9. Add analytics only for non-sensitive operational metrics (for example, form start, successful submit, validation failure); do not transmit free-text report content to analytics.

### Deliverables

- Public submission and acknowledgement routes.
- Private upload pipeline with failure/retry handling.
- Unit and integration tests for valid/invalid submissions and attachments.
- Responsive accessibility review notes.

### Verification

- A person can submit only a description from a representative phone browser and receive a reference.
- Uploading a permitted screenshot creates an attachment record and private storage object.
- Invalid/oversized/disallowed files are rejected before storage and never produce a report attachment.
- A transient upload failure does not erase entered text.
- Submitted report data is not reachable through an unauthenticated URL or bucket listing.

### Exit criteria

An external tester can reliably create a useful report without an account, while the result stays private to the internal team.

## 6. Phase 3 — Internal review and lifecycle management

### Objective

Provide the small internal queue needed to find reports, add context, keep the record accurate, and close items responsibly.

### Tasks

1. Integrate Supabase Auth with passwordless magic-link login and the approved email allowlist.
2. Implement server-side authorisation middleware/dependencies and map authenticated users to `viewer` or `manager` in `internal_users`.
3. Build `/manage/login`, `/manage/reports`, and `/manage/reports/{reference}`.
4. Build the reports list with default reverse-chronological order, queue counts, keyword search, status filter, and type filter. Paginate from the beginning; do not attempt sophisticated analytics.
5. Build a report detail page that presents the submitted report, permitted technical context, attachment links, internal notes, resolution note, and chronological history distinctly.
6. Implement status transitions and timestamp handling. Managers can update status, record an optional internal note, and must provide a resolution note for Resolved/Closed.
7. Implement a manager-only “mark duplicate” action that selects and links to the canonical report. Do not merge or delete the duplicate record.
8. Append a `report_history` record for every creation, attachment, note, duplicate link, and status change. Never edit historic entries in the interface.
9. Serve attachment download/view actions via short-lived signed URLs only after a server-side authorisation check.

### Deliverables

- Protected internal management routes.
- List/detail/review pages and lifecycle controls.
- Search/filter/pagination and basic queue counts.
- Complete event-history coverage.

### Verification

- A viewer can inspect reports but cannot write notes or alter state.
- A manager can change each supported status and the corresponding audit event is accurate.
- Resolved/Closed cannot be selected without a resolution note.
- A duplicate remains findable, links to its canonical report, and retains its own history.
- Search finds reference, description, notes, and supplied reporter name without exposing data to unauthenticated users.
- Signed attachment links expire and cannot be created by an unauthorised user.

### Exit criteria

Internal reviewers can manage the full report lifecycle without reverting to WhatsApp as the source of truth.

## 7. Phase 4 — Hardening, operations, and release candidate

### Objective

Prove the service is safe enough for a controlled external group, is recoverable, and can be operated by the team.

### Tasks

1. Perform focused security review: authentication and role tests, input/output escaping, CSRF/session protections as applicable, rate-limit tests, restrictive CORS, secure headers, and storage isolation.
2. Test attachment handling with type spoofing, oversized files, unsupported files, interrupted uploads, and attempts to access arbitrary object keys.
3. Test responsive behaviour and form error states on representative iOS Safari and Android Chrome devices. Check keyboard flow, contrast, labels, focus states, and minimum touch-target size.
4. Add production error monitoring, uptime/health monitoring, and alerts to the named service owners. Avoid report content and sensitive metadata in telemetry.
5. Configure and verify Supabase backup/PITR settings applicable to the chosen plan. Define periodic database export and attachment recovery procedure.
6. Conduct a restore drill in a non-production environment: recover a sample report, its history, and an attachment; record elapsed time and responsible owner.
7. Add deployment automation or a documented repeatable deployment checklist, including migration order, environment variables, rollback, and health verification.
8. Finalise the reviewer operating guide: daily new-report review, status meanings, resolution note expectations, duplicate handling, escalation through existing team channels, and retention process.
9. Conduct an internal pilot with a small set of team members and fix only defects that block core collection, privacy, access, or traceability.

### Deliverables

- Release checklist, threat/abuse review, and test evidence.
- Monitoring and alert configuration.
- Tested backup/restore procedure.
- Operations guide and internal pilot feedback log.

### Verification

- Unauthorised access, role escalation, direct storage access, and invalid upload tests fail safely.
- The service passes the PRD's mobile acceptance tests.
- A restore drill succeeds for database data and attachment access.
- A deployment into a production-like environment succeeds using only documented steps.

### Exit criteria

There are no unresolved critical issues involving data loss, data exposure, unauthorised management access, or inability to submit a basic report from a mobile browser.

## 8. Phase 5 — Closed-test launch and early operation

### Objective

Launch with a controlled tester group and confirm that the system works in the actual reporting workflow.

### Tasks

1. Deploy production, apply migrations, configure the private storage bucket, and verify monitoring/health checks.
2. Create/activate internal manager accounts and test the management login before sharing the tester URL.
3. Send testers a short introduction that states the purpose, the report URL, what makes a helpful report, supported attachment limits, and the privacy notice.
4. Use the agreed daily review routine. New reports must be reviewed within one business day unless the team formally changes the target.
5. Monitor submission successes/failures, attachment errors, response time, and evidence of spam; introduce CAPTCHA or tighter rate limiting only when required.
6. After the first week, review success measures: completion rate, time to first review, unresolved queue, duplicate volume, and any reports still being handled only in chat.
7. Record extension requests separately; do not add features during the testing window unless they remove a meaningful blocker or risk.

### Launch gate

Release the controlled URL only when all are true:

- public reporting works end-to-end on iOS and Android;
- internal authorisation and signed attachment access have passed tests;
- private storage, backup, and restore procedure have been verified;
- monitoring is active and owners are named;
- the privacy notice, upload limits, and reviewer operating guide are published;
- no critical security, privacy, data-loss, or mobile-submission defects are open.

## 9. Work deliberately deferred until evidence justifies it

- Tester accounts, report-status lookup, tester comments, and notifications.
- Assignment, priority/severity, teams, sprints, boards, and planning views.
- Automatic duplicate detection, AI classification, and integration with development tools.
- In-app reporting, crash/log capture, application-version links, and entity/screen context.
- External API, webhooks, analytics dashboards, and broad public use.

## 10. Initial build backlog (ordered)

1. Create project/configuration skeleton and developer documentation.
2. Provision development Supabase project, schema migrations, RLS, and private storage bucket.
3. Add report, history, attachment, and internal-user service tests.
4. Implement public report creation without attachments.
5. Add secure upload validation/storage and acknowledgement page.
6. Add Supabase Auth, allowlist, and manager/viewer authorisation.
7. Implement internal list/search/filter and report detail pages.
8. Add lifecycle actions, internal notes, resolution requirement, and duplicate linking.
9. Add signed attachment access, rate limiting, health checks, monitoring, and backup documentation.
10. Execute mobile, security, restore, and pilot acceptance tests; deploy only after launch gate approval.

## 11. Decisions required before Phase 1 begins

| Decision | Recommended initial choice | Why it cannot be deferred |
| --- | --- | --- |
| Data region | Supabase region nearest the team and consistent with data obligations | Determines where test reports and attachments live |
| Internal access | Explicit email allowlist with magic links | Defines the authorisation model and onboarding flow |
| Attachment policy | 5 files; 25 MB/file; 75 MB/report; images/video/PDF only | Drives validation, host limits, storage cost, and tester instructions |
| Retention | Set a written report/attachment duration and review cadence | Needed for privacy notice and operational cleanup |
| Production host | Managed Python ASGI host with HTTPS and health checks | Shapes deployment, secrets, logs, and uptime monitoring |
| Operational owner | Named primary and backup reviewer | Required to meet the one-business-day review expectation |

