# PRODUCT.md — Report Log Multi-Tenant Platform

## 1. Product Identity & Purpose

**Report Log** is an open-source, multi-tenant feedback and defect-reporting platform for testing software applications, platforms, and products.

### Core Workflow
> **Collect → Organise → Track → Resolve**

Report Log bridges the gap between raw feedback (from beta testers and QA engineers today; automated test suites are planned) and actionable engineering resolution.

It is **deliberately not** a bloated project management tool:
- NO sprint boards, Gantt charts, epics, story points, or velocity trackers.
- Focus strictly on: **capturing reports with rich reproduction context, organising them within team workspaces, tracking triage lifecycle, and recording resolution.**

---

## 2. Multi-Tenancy Mental Model

The multi-tenant architecture is structured around two key tiers:

```
┌────────────────────────────────────────────────────────┐
│ Organization / Workspace (Tenant)                      │
│ - Account boundary, team membership, billing, settings │
├────────────────────────────────────────────────────────┤
│   Project / Product Under Test                         │
│   - Mobile iOS App, Merchant Portal, Checkout API...   │
│   - Public submission portal: /submit/:org/:project    │
│   - (Planned) API keys & CI/CD pipeline ingestion      │
│   - Issue queue & triage history                       │
└────────────────────────────────────────────────────────┘
```

### User Personas & Roles
1. **Organization Owner / Admin**
   - Creates and configures the workspace.
   - Invites and manages team members with role-based access (Owner, Admin, Manager, Viewer).
   - Manages projects and their public intake links.
   - *(Planned)* Generates API keys for automated test suites.
2. **Triage Manager / Lead**
   - Reviews incoming reports in the queue.
   - Changes report lifecycle status (New → Reviewing → In Progress → Resolved / Closed, plus Duplicate, Cannot Reproduce, Won't Fix, and Deferred). Resolving or closing requires a resolution note.
   - Records internal investigation notes and resolution notes.
3. **Internal Viewer**
   - Reads report queues, inspects attachments, and reviews reproduction diagnostics.
   - Read-only access; cannot mutate report statuses or manage team access.
4. **External Beta Tester**
   - Submits feedback via frictionless, mobile-first public forms (`/submit/:org/:project`).
   - Never needs a login account. (The private tester roster is internal record-keeping and does not gate the form.)

---

## 3. Product Rules & Constraints

1. **Strict Data Isolation**: An authenticated user may only view and mutate data belonging to organizations they are a member of. The single platform administrator can see every organization, plus *unassigned* reports sent through the shared `/report` form.
2. **Context Persistence**: The active organization and project must always be visually identifiable in the UI.
3. **Traceability**: Every report maintains an immutable audit trail of events (created, status changed, note added, duplicate linked, attachment uploaded).
4. **Resilient Attachment Storage**: Evidence (screenshots, recordings, PDFs) is stored in a private bucket (object keys `reports/{report_id}/…`), validated by file content, and only ever served through signed URLs that expire after five minutes. Access is checked per report against the viewer's organization membership.
