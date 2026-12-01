# PRODUCT.md — Report Log Multi-Tenant Platform

## 1. Product Identity & Purpose

**Report Log** is an open-source, multi-tenant feedback and defect-reporting platform for testing software applications, platforms, and products.

### Core Workflow
> **Collect → Organise → Track → Resolve**

Report Log bridges the gap between raw feedback (from beta testers, QA engineers, and automated test suites) and actionable engineering resolution.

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
│   - API Keys & CI/CD pipeline ingestion                │
│   - Issue queue & triage history                       │
└────────────────────────────────────────────────────────┘
```

### User Personas & Roles
1. **Organization Owner / Admin**
   - Creates and configures the workspace.
   - Invites and manages team members with role-based access (Owner, Admin, Manager, Viewer).
   - Generates API keys for automated test suites.
2. **Triage Manager / Lead**
   - Reviews incoming reports in the queue.
   - Changes report lifecycle status (New → In Triage → In Progress → Resolved / Closed / Duplicate).
   - Records internal investigation notes and resolution notes.
3. **Internal Viewer**
   - Reads report queues, inspects attachments, and reviews reproduction diagnostics.
   - Read-only access; cannot mutate report statuses or manage team access.
4. **External Beta Tester**
   - Submits feedback via frictionless, mobile-first public forms (`/submit/:org/:project`).
   - Does not require a login account unless restricted to a closed tester roster.

---

## 3. Product Rules & Constraints

1. **Strict Data Isolation**: An authenticated user may only view and mutate data belonging to their active organization.
2. **Context Persistence**: The active organization and project must always be visually identifiable in the UI.
3. **Traceability**: Every report maintains an immutable audit trail of events (created, status changed, note added, duplicate linked, attachment uploaded).
4. **Resilient Attachment Storage**: Evidence (screenshots, recordings, logs) is stored in private, tenant-partitioned buckets with time-limited signed URLs.
