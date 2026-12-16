# Product Requirements Document: Feedback & Issue Tracker

**Status:** Draft for review  
**Product:** Closed-testing feedback and issue tracker  
**Initial delivery:** Independent mobile-friendly web application, served by FastAPI  
**Primary principle:** Collect → Organise → Track → Resolve

## 1. Summary

Build a small, reliable web application that lets closed testers and internal team members submit feedback, defects, suggestions, and unexpected behaviour through one simple URL. Internal authorised users can review, search, update, and preserve the history of each report.

The product replaces feedback getting lost in WhatsApp threads. It is not a project-management system, sprint board, help desk, or Jira replacement.

## 2. Problem

Closed testers will report a mixture of bugs, usability concerns, product ideas, and general observations. WhatsApp is useful for conversation, but it does not provide a dependable record, a clear report state, deduplication, searchable evidence, or a view of outstanding work.

The team needs one persistent source of truth that answers: what was reported, by whom and when, its present status, what was done, and whether it is resolved.

## 3. Goals and success measures

### Goals

1. Let a tester submit a useful report from a mobile browser in under two minutes.
2. Preserve every submitted report and its material status history.
3. Give internal users a lightweight queue for reviewing and resolving reports.
4. Support screenshot, image, and short video evidence without making attachments mandatory.
5. Keep the system independent from the main application's backend and database in v1.

### Success measures for the closed-test phase

| Measure | Target |
| --- | --- |
| Submission completion rate | At least 90% of started forms are submitted |
| Time to first internal review | 90% of reports reviewed within one business day |
| Lost reports | 0 reports known only through chat after rollout |
| Report traceability | 100% have reference, created time, type, current status, and history |
| Mobile usability | Core report flow works on current iOS and Android browsers |

## 4. Users

### External tester

Wants to say “I found something” with minimal friction. They should not need to understand prioritisation, tickets, internal owners, or delivery process.

### Internal reporter

May submit a report exactly as a tester does, while optionally identifying themselves as an internal team member.

### Internal manager

Reviews incoming reports, finds related reports, changes their lifecycle state, records internal notes, and closes the loop.

## 5. Scope

### v1 included

- A public, mobile-first report submission page.
- Required description; optional type, additional context, reporter name/contact, and attachments.
- Automatically generated human-readable reference, submission time, origin, and basic browser/device context.
- Managed report list and detail view for authorised internal users.
- Search, status filter, and type filter.
- Status changes with immutable history entries.
- Internal notes visible only to internal users.
- Attachment upload, secure storage, and authorised internal viewing/downloading.
- Basic summary counts for New, Reviewing, In Progress, and unresolved reports.
- Independent deployment, monitoring, backup/recovery procedures, and retention policy.

### Explicitly out of scope for v1

- Sprints, boards, estimates, epics, roadmaps, or project planning.
- Assignments, priorities, severity, SLAs, or automated escalation.
- Tester-facing account dashboards, comments, or report-status tracking.
- Publicly visible report data.
- Automated duplicate detection, AI triage, or application log/crash ingestion.
- Notifications, integrations with chat/development tools, and email workflows.
- Direct coupling to the main application or its database.

These may be considered later only when the closed-test process proves a need.

## 6. Product requirements

### 6.1 Submission experience

The page should open directly to a short form headed **“Tell us what you found.”** It must be comfortable on a phone, require no training, and avoid internal terminology.

| Field | Requirement |
| --- | --- |
| Description | Required multiline text. Prompt the reporter to say what happened, what they expected, and where it occurred. |
| Type | Optional single-select: Bug, Suggestion, Improvement, Usability feedback, General feedback, Other. Default: “Not sure”. |
| Additional notes | Optional text area for steps, context, possible cause, or other details. |
| Attachments | Optional. Allow images, videos, and PDFs initially; multiple files, with clearly stated file-count and size limits. |
| Name/contact | Optional in public submission. Explain that it is used only to ask follow-up questions. |

After validation, the system creates a report, displays its reference (for example, `RPT-20260814-0042`), and confirms that the team has received it. Do not promise a response time.

The form must use clear validation, preserve text if upload fails, provide upload progress, and offer a retry path. Users may submit without an attachment if upload is unavailable.

### 6.2 Automatically captured context

Collect only information that improves triage or reproduction:

- generated report reference;
- submitted timestamp (UTC, shown in the team's local timezone);
- source: external submission or internal user;
- browser user-agent and derived browser/operating-system family where available;
- screen viewport dimensions;
- optional application version/build field when it becomes available from a future app link/integration.

Do not collect precise location, device identifiers, contacts, passwords, authentication tokens, application data, or detailed fingerprinting data. Present a brief privacy notice before submission.

### 6.3 Report management

Authorised internal users can access a compact management area. The default view is a reverse-chronological report list with reference, concise description preview, type, status, reporter (when supplied), and last updated time.

Required functions:

- keyword search across reference, description, notes, and optional reporter name;
- filter by current status and report type;
- open a report detail page with all submitted data, attachments, context, internal notes, and history;
- change status with an optional internal note;
- add an internal note without changing status;
- mark a report as a duplicate and link it to the canonical report;
- record a short resolution note before Resolved or Closed;
- view simple queue counts.

Internal notes and resolution details are not shown on the public submission page.

### 6.4 Lifecycle

Use a deliberately small status model:

| Status | Meaning |
| --- | --- |
| New | Submitted and awaiting first review. |
| Reviewing | Team is triaging, clarifying, or validating it. |
| In Progress | A confirmed item is actively being addressed. |
| Resolved | A change or decision has addressed the report; verification may still occur. |
| Closed | Final state after verification or final disposition. |
| Duplicate | Same underlying report as another record; canonical report is linked. |
| Cannot Reproduce | Team could not validate with available information. |
| Won’t Fix | Valid report, but intentionally not being addressed. |
| Deferred | Valid report deliberately postponed. |

Every status transition records previous status, new status, actor, timestamp, and any accompanying note. “Unresolved” means New, Reviewing, In Progress, Cannot Reproduce, or Deferred; the dashboard should make this definition visible.

## 7. Minimum viable data model

The application uses a relational model. IDs below are UUIDs; `reference` is the human-readable unique report number.

### `reports`

| Field | Notes |
| --- | --- |
| id, reference | Primary key and immutable user-facing reference |
| description, additional_notes | Required description; optional notes |
| type, status | Controlled enum values |
| source | `external` or `internal` |
| reporter_name, reporter_contact | Nullable and voluntarily provided |
| submitted_at, updated_at, resolved_at, closed_at | UTC timestamps |
| reporter_context | Small JSON document for permitted browser/device context |
| duplicate_of_report_id | Nullable self-reference |
| resolution_note | Nullable internal text |

### `attachments`

`id`, `report_id`, original filename, MIME type, byte size, storage object key, uploaded timestamp. Store object keys rather than public URLs.

### `report_history`

`id`, `report_id`, event type (`created`, `status_changed`, `note_added`, `duplicate_linked`, `attachment_added`), prior/new status where relevant, event text, actor user ID or `external`, and timestamp.

### `internal_users`

Minimal internal identity mapping: authenticated account ID, display name, email, role (`manager` or `viewer`), active flag, and created timestamp. v1 needs only two roles: **viewer** may review; **manager** may change status and add notes.

This model is intentionally sufficient for v1 and leaves natural extension points for app version, feature links, assignee, severity, and comments without requiring them now.

## 8. Authentication and access

### Recommended v1 decision

- **External reporters:** no account. Use a non-indexed submission URL protected by bot controls, rate limiting, server-side validation, file restrictions, and monitoring. Add an optional name/contact field.
- **Internal users:** require authentication through Supabase Auth. Start with an allowlisted email domain or explicit email allowlist, preferably using passwordless magic-link login. Roles are checked server-side and enforced through database policies.

This keeps tester friction very low while protecting management functions. A random URL alone is not a security control; the submission endpoint still requires abuse protections. If testing contains sensitive data or public abuse becomes material, switch the tester entry point to invitation links or tester accounts as a defined follow-up—not an emergency redesign.

## 9. Technical approach

### Recommended architecture

- **Web application:** FastAPI serves server-rendered HTML templates and static assets. Use progressive enhancement or small JavaScript only where it improves uploads, filtering, and responsiveness; avoid a separate SPA for v1.
- **Data and identity:** Supabase Postgres and Supabase Auth.
- **Files:** private Supabase Storage bucket. The server validates and uploads objects; internal viewers receive short-lived signed URLs only after authorisation.
- **Application API:** FastAPI owns validation, public submission, management actions, and authorization checks. Use Supabase's service role only on the server and never expose it in the browser.
- **Hosting:** a managed service suitable for Python ASGI applications (for example, Render, Fly.io, Railway, or a small container host) with HTTPS, environment secret management, and health checks.

The browser must not have direct write access to data tables or storage in v1. Use server-mediated uploads so the application can enforce size, type, rate, and malware-scanning policy later.

### Attachment guardrails

Initial defaults, configurable before launch:

- images: JPEG, PNG, WebP; videos: MP4/MOV; document: PDF;
- maximum 5 files per report;
- maximum 25 MB per file and 75 MB per report;
- verify MIME type and file signature server-side, generate non-guessable storage keys, and reject executable/archive formats;
- private bucket, no public object listing, and an attachment retention policy;
- integrate malware scanning before making broadly available if upload volume or risk warrants it.

## 10. Security, privacy, and reliability

- Enforce HTTPS and secure session cookies.
- Rate-limit public submission by IP with a reasonable burst limit; add CAPTCHA/Turnstile only if abuse is observed or required by threat assessment.
- Validate and safely render all user-provided text; never render report content as HTML.
- Strip/ignore unneeded file metadata where feasible and disclose stored information in a concise privacy notice.
- Protect internal management routes and audit status-changing actions through `report_history`.
- Configure Supabase point-in-time recovery/backups for the selected plan, and document restoration ownership and frequency.
- Keep attachment storage in a private bucket; maintain periodic backup/export policy for attachments as well as database data.
- Log operational failures without logging submission content, auth secrets, or signed URLs.

## 11. Interface structure

### Public

1. `/report` — single-page submission form and privacy notice.
2. `/report/thanks/{reference}` — acknowledgement and reference only.

### Internal

1. `/manage/login` — authenticated entry.
2. `/manage/reports` — counts, search, filters, and compact report list.
3. `/manage/reports/{reference}` — report details, attachments, status controls, internal notes, and history.

The management interface should use a list/detail pattern, not a dense dashboard. It must remain usable on mobile, though it is optimised for the internal team's desktop/tablet workflow.

## 12. Acceptance criteria for v1

1. An unauthenticated tester can create a report from a phone with only a description and receives a unique reference.
2. A report persists after refresh and is visible to authenticated internal users.
3. Valid attachments are stored privately and can be viewed by authorised internal users.
4. Non-authorised users cannot access the management area, internal notes, report list, or attachments.
5. An internal manager can search/filter reports, change status, add a note, record a resolution, and link a duplicate.
6. Report history accurately captures creation, attachment additions, notes, duplicate links, and every status change.
7. New reports default to `New`; counts and filters reflect state correctly.
8. The public form, including error states, is tested on representative iOS and Android mobile browsers.
9. Backup/restore process and attachment recovery responsibility are documented before test launch.

## 13. Future-compatible decisions

Keep these contracts stable to enable later integration without coupling v1:

- accept optional `app_context` JSON with a strict allowlist and schema version;
- use a stable report reference and UUID, never a UI-dependent identifier;
- store source separately from reporter identity;
- keep attachments as storage objects linked by metadata;
- expose a versioned, authenticated server API only when in-app reporting is introduced;
- make app version, build, screen, entity reference, and log bundle optional additions—not required fields today.

## 14. Delivery plan

### Phase 0 — Product and operational setup

Approve this PRD, choose Supabase project/region, identify internal managers, define the privacy notice and data-retention period, select hosting, and agree attachment limits.

### Phase 1 — Usable MVP

Implement database migrations, FastAPI submission flow, private uploads, internal authentication, list/detail management pages, lifecycle history, and basic filters. Test the full flow with a small internal group.

### Phase 2 — Closed-test readiness

Perform mobile/browser testing, security and authorisation checks, restore drill, upload-limit testing, monitoring setup, and a short operating guide for reviewers. Distribute the controlled URL to testers only after these checks pass.

## 15. Open decisions to confirm before implementation

1. Expected tester count and maximum practical video size.
2. Whether reports might contain sensitive customer or production information, which determines retention and invitation requirements.
3. Internal login method: allowlisted individual emails versus a company email domain.
4. Which timezone internal users should see by default.
5. Attachment retention period and whether resolved reports are ever archived/deleted.
6. Selected hosting provider and Supabase region aligned with the team's data-residency needs.

