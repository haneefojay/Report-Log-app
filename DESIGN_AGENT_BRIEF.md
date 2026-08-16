# Report Log — Product and Screen Design Handoff

## Purpose of this document

This document describes the current product, all user-visible screens, fields, permissions, states, and behavioural constraints for a UI-only redesign.

The application is a lightweight feedback and issue-tracking system for a closed testing programme. It is deliberately **not** a project-management platform. Its core job is:

> Collect feedback → organise it → allow the internal team to track it → resolve it.

The functionality is complete and working. The redesign must improve presentation, layout, hierarchy, usability, responsiveness, and interaction clarity **without removing, renaming, or changing the underlying controls, fields, permissions, routes, validation rules, or workflow behaviour**.

Do not propose or require a particular colour palette or typography choice. Those decisions are intentionally left to the design agent.

---

## 1. Product context

### Primary audiences

1. **External closed testers**
   - Mostly arrive from a direct web URL after encountering something in a mobile app.
   - May be non-technical.
   - Need to report a bug, idea, unexpected behaviour, usability issue, or general feedback quickly.
   - Do not have accounts and must not be asked to learn internal product or engineering terms.
   - Often use a phone and may need to attach a screenshot, screen recording, or PDF.

2. **Internal viewers**
   - Can sign in through a passwordless magic-link flow.
   - Can view the report queue, search/filter reports, open a report, inspect evidence, and read the audit history.
   - Cannot change report status, add internal notes, or manage access.

3. **Internal managers**
   - Can do everything an internal viewer can do.
   - Can update report status, add internal notes, add a resolution note, and mark a report as a duplicate of another report.

4. **One configured administrator**
   - The administrator’s email is configured once on the server using `APP_ADMINISTRATOR_EMAIL`.
   - Can do everything a manager can do.
   - Is the only user permitted to open and manage the access directory.
   - Can add, edit, view, and deactivate internal-team and tester-roster email records.

### Product boundaries

The redesign must not turn this into Jira, Linear, Zendesk, a sprint board, or a team chat product. It has no assignments, priorities, severity levels, sprints, planning boards, public discussion threads, notifications, or tester portal.

---

## 2. Information architecture and main routes

| Route | Screen | Audience | Purpose |
| --- | --- | --- | --- |
| `/report` | Public report form | External testers and internal users | Submit feedback or an issue without an account. |
| `/report/thanks/{reference}` | Submission confirmation | Reporter | Confirm successful submission and show a permanent report reference. |
| `/report/help` | Reporting and privacy information | Public | Explain helpful reports, file limits, privacy, and next steps. |
| `/manage/login` | Internal sign-in | Internal users | Request a passwordless magic link. |
| `/manage/auth/callback` | Sign-in completion | Internal users | Process the magic link and establish the session. |
| `/manage/reports` | Internal report queue | Viewers, managers, administrator | Find, filter, review, and open reports. |
| `/manage/reports/{reference}` | Report detail / investigation workspace | Viewers, managers, administrator | Inspect a report, evidence, context, history, and—where allowed—update it. |
| `/manage/access` | Access directory | Administrator only | Maintain internal sign-in access and the private tester roster. |
| `/manage/access` forbidden state | Access denied | Logged-in non-administrator | Explain that the directory is restricted. |
| `/manage/reports/{reference}` not-found state | Report not found | Internal users | Explain that a report reference cannot be found or accessed. |

Attachment “View” and “Download” actions are secure redirects rather than standalone product pages. They must remain clearly represented in the report detail interface.

---

## 3. Global experience and non-negotiable interaction rules

### Public area

- The public experience must remain simple, reassuring, and mobile-first.
- It must not require registration or sign-in.
- The main public navigation contains:
  - Brand/home link to the report form.
  - “How it works” link to the reporting/privacy page.
  - Theme control.
- A keyboard “Skip to main content” link exists and must remain available.
- The public report description is the only required submission field.

### Internal area

- Internal screens have an application header with:
  - Brand/workspace link back to the report queue.
  - Theme control.
  - Signed-in user display name.
  - Sign-out control.
  - “Access directory” navigation link for the administrator only.
- The access directory must never appear to viewers or ordinary managers.
- All internal pages require a valid internal session.

### Theme control

- A visible theme-control button is available in public and internal headers.
- It switches between light and dark presentation and remembers the user’s choice for that browser.
- The redesign can change the visual treatment and placement, but not remove the control or theme support.

### General behaviour

- Use responsive layouts for phones, tablets, and desktop widths.
- Preserve keyboard navigation, visible focus indication, semantic labels, native form controls where appropriate, error announcements, and reduced-motion support.
- Long report descriptions, report references, filenames, email addresses, names, and metadata must wrap rather than become inaccessible.
- Any control that submits data must retain a clear pending/loading state.
- The application contains sensitive internal report data; no redesign may expose reports, directory entries, attachments, or internal notes publicly.

---

## 4. Public reporting flow

### Screen A — Public report form

**Route:** `/report`  
**Purpose:** Let a tester say “I found something” with as little friction as possible.

#### Required content and fields

1. **Page framing content**
   - Closed-testing feedback context label.
   - Main heading: “Tell us what you found.”
   - Reassuring short explanation that reports will be reviewed by the team.
   - Short statement that only the description is required.

2. **Description — required**
   - Visible label: “What happened?”
   - Required indicator.
   - Helper text asking for what happened, what was expected, and where it happened.
   - Multi-line text area.
   - Example placeholder.
   - Server validation error directly below this field when invalid.
   - This is the dominant task and should remain visually prominent.

3. **Feedback type — optional**
   - Visible label: “What kind of feedback is this?”
   - Helper text explaining that “Not sure” is acceptable.
   - Single-select options, all of which must remain available:
     - Not sure
     - Bug
     - Suggestion
     - Improvement
     - Usability feedback
     - General feedback
     - Other
   - Server validation error directly below this field if relevant.

4. **Attachments — optional**
   - Visible label: “Add a screenshot or video”.
   - Helper text showing the current file-count and size limits.
   - Native multiple-file picker; on desktop, it also supports drag and drop.
   - A live selection message that shows either the selected filename or the number of selected files.
   - Accepted file types must remain:
     - JPEG / JPG
     - PNG
     - WebP
     - MP4
     - MOV / QuickTime video
     - PDF
   - Current limits must remain represented in the UI:
     - Up to 5 files.
     - 25 MB per file.
     - 75 MB total per report.
   - File validation errors appear directly below this field and tell the reporter to choose the files again before resubmitting.

5. **Additional notes — optional**
   - Visible label: “Anything else that may help?”
   - Helper text with examples: steps taken, additional context, or a possible cause.
   - Multi-line text area.

6. **Optional contact disclosure**
   - Collapsible section: “Would you like us to contact you?”
   - It must remain optional and collapsed by default.
   - Contains two fields:
     - **Your name** — text input, optional.
     - **Email or phone number** — text input, optional.
   - Supporting text explains that this is only for a follow-up question.

7. **Privacy and context notice**
   - Explain that the system records time and basic browser/display information for reproduction.
   - Ask people not to enter passwords, access codes, or private customer information.
   - Link to the reporting/privacy page.

8. **Primary action**
   - “Send report” submission button.
   - On submit, its pending state reads “Sending…” and becomes disabled to prevent duplicate submissions.

#### Invisible but important automatic capture

The reporter does not enter these fields, but the UI must continue to support their capture:

- Submission timestamp.
- Browser family.
- Operating system family.
- Browser user-agent string.
- Browser viewport width and height.
- Source is recorded as external.

Do not add fields for device identifiers, location, passwords, access tokens, or other sensitive personal information.

#### Error and failure states

- A form-level error summary appears at the top when there are one or more errors.
- The summary must link to the applicable description, type, or attachment field.
- Focus moves to the summary after a failed submit.
- The form retains entered text after validation or temporary persistence failures.
- Rate-limit state tells the user to wait before sending another report.
- Storage/persistence failure makes it clear that the report was not saved and the user can retry.

### Screen B — Report received / confirmation

**Route:** `/report/thanks/{reference}`  
**Purpose:** Confirm handoff and provide a durable reference.

#### Required content and controls

- “Report received” context label.
- Thank-you heading.
- Short statement confirming that the feedback has been recorded for review.
- A clear, highly legible reference/receipt block containing the generated report ID.
  - Format: `RPT-YYYYMMDD-XXXXXXXX`.
  - Example: `RPT-20260815-0A034FB5`.
- Explanation that the reporter should keep the reference for follow-up.
- “Send another report” action returning to `/report`.
- “Reporting and privacy information” link returning to `/report/help`.

There is no public report-status lookup and no public report detail page. The reference is confirmation/traceability, not a login credential.

### Screen C — Reporting and privacy information

**Route:** `/report/help`  
**Purpose:** Reduce uncertainty before a tester submits feedback.

#### Required content sections

1. **What makes a helpful report?**
   - Explain that useful reports describe what happened and expected behaviour.
   - Ask for the relevant screen/step when possible.
   - Encourage screenshots or short videos when helpful.
   - Reassure people that technical language and perfect reproduction are not required.

2. **Attachments**
   - Current max file count, per-file size, total size.
   - Supported file types: JPEG, PNG, WebP, MP4, MOV, PDF.

3. **What we record and how we use it**
   - Report text, attached files, submission time, browser, operating system, and display details.
   - State that reports and attachments are private to authorised internal reviewers.
   - Clear guidance not to submit passwords, access codes, payment details, private customer data, or other sensitive information.
   - State that name/contact fields are optional.

4. **What happens next?**
   - Reporter receives a reference after submission.
   - Team reviews new reports on business days.

5. **Primary action**
   - “Send a report” action back to the public form.

---

## 5. Internal authentication flow

### Screen D — Internal sign-in

**Route:** `/manage/login`  
**Audience:** Authorised internal reviewers and the administrator.

#### Required content and fields

- Internal-workspace context label.
- Heading: “Review reports”.
- Explanation that an approved work email receives a one-time sign-in link.
- **Work email address** field:
  - Email input.
  - Required.
  - Maximum length 254 characters.
  - Helper text saying that the address must be approved for internal review access.
- Primary action: “Send sign-in link”.
  - Pending state: “Sending…”.

#### States

- **Initial state:** email field and submit action.
- **Success state:** “Check your inbox” message. It intentionally does not reveal whether a particular email is approved, which helps avoid account enumeration.
- **Failure state:** inline alert explaining why sign-in could not proceed, including invalid email, rate limiting, configuration issues, or delivery failure.

### Screen E — Completing sign-in

**Route:** `/manage/auth/callback`  
**Purpose:** Complete the magic-link session safely.

#### Required content and states

- Internal-workspace context label.
- Heading: “Completing sign in”.
- Live status message while the browser completes secure authentication.
- On success, redirect automatically to the report queue.
- On failure or expired/invalid link, replace the status message with an alert and recovery direction to request a new link.
- JavaScript-disabled state must remain: explain that JavaScript is required to complete the link and offer a support/retry path.

---

## 6. Internal report workspace

### Screen F — Report queue

**Route:** `/manage/reports`  
**Audience:** Viewers, managers, administrator.

**Purpose:** A compact operational overview where the team can understand what is outstanding and open a report quickly.

#### Required header controls

- Brand/workspace link to the queue.
- Access-directory link only for the administrator.
- Theme control.
- Current signed-in person’s display name.
- Sign out.

#### Required queue content

1. **Queue introduction**
   - Internal-workspace context label.
   - Heading: “Report queue”.
   - Unresolved-report count.
   - The definition of unresolved currently includes:
     - New
     - Reviewing
     - In Progress
     - Cannot Reproduce
     - Deferred

2. **Status summary metrics**
   - One selectable metric for each lifecycle status.
   - Selecting a metric filters the queue to that status.
   - All statuses must remain represented:
     - New
     - Reviewing
     - In Progress
     - Resolved
     - Closed
     - Duplicate
     - Cannot Reproduce
     - Won’t Fix
     - Deferred

3. **Find reports filter area**
   - **Search** text field.
     - Searches report reference, description, additional notes, and reporter name.
   - **Status** select.
     - “All statuses” plus every lifecycle status above.
   - **Type** select.
     - “All types” plus every public report type.
   - “Apply filters” action.
   - Pending state: “Applying…”.

4. **Matching-results heading**
   - Shows the current number of matching reports.

5. **Report list**
   - Default order is most recently updated first.
   - Every list item is one clickable route to the report detail screen.
   - Each row must show:
     - Report reference.
     - Report description (a short, scan-friendly representation of the submitted description).
     - Report type.
     - Reporter name when it was supplied.
     - Labelled status.
     - Last-updated time.
     - Attachment count when attachments exist.

6. **No-results state**
   - Heading explaining that no reports match the chosen filters.
   - Recovery guidance.
   - “Clear filters” action returning to the unfiltered queue.

### Report lifecycle meaning

The redesign should make these labels easily distinguishable without changing their meaning:

| Status | Meaning |
| --- | --- |
| New | Submitted and not yet reviewed. |
| Reviewing | Being assessed or investigated. |
| In Progress | Work is actively underway. |
| Resolved | A solution has been recorded. A resolution note is required when selected. |
| Closed | Finalised/closed. A resolution note is required when selected. |
| Duplicate | Linked to a canonical report rather than deleted or merged. |
| Cannot Reproduce | Team could not reproduce the observation. |
| Won’t Fix | Team intentionally will not address it. |
| Deferred | Valid item postponed for later. |

### Screen G — Report detail / investigation workspace

**Route:** `/manage/reports/{reference}`  
**Audience:** Viewers, managers, administrator.

**Purpose:** Give the internal team a complete, traceable record for one report.

#### Required top content

- Back action to the report queue.
- Report reference.
- Report type as the primary report title/category.
- Current labelled status.
- If an update could not be saved, show a clear error alert near the top.

#### Required information sections, in this order

1. **What was reported**
   - Full submitted description; preserve line breaks.
   - **Additional notes** subsection only when notes were supplied.

2. **Attachments / evidence**
   - Section heading: “Attachments”.
   - If attachments exist, each attachment must show:
     - Original filename.
     - MIME type.
     - File size.
     - Inline preview when browser-previewable:
       - Image preview for image files.
       - Video player with controls for video files.
       - PDF document preview for PDFs.
     - Explicitly explain when a file type cannot be previewed.
     - Three actions for every attachment:
       - **View** — opens a secure, short-lived preview link in a new tab.
       - **Download** — gets a secure, short-lived download link.
       - **Share** — uses supported device sharing or copies a secure internal link.
   - Shared/view/download links are private, expire after five minutes, and require an authorised internal recipient. This security behaviour must not change.
   - If no attachments exist, show “No attachments were provided.”
   - If a preview cannot load, retain View and Download as recovery actions.

3. **Reporter and context**
   - Submitted date/time.
   - Source (external or internal).
   - Reporter name, or “Not provided”.
   - Reporter contact, or “Not provided”.
   - Browser family, or “Not captured”.
   - Operating system, or “Not captured”.

4. **History**
   - Chronological, immutable activity history.
   - Each item can include:
     - Event type: created, status changed, internal note added, duplicate linked, or attachment added.
     - Occurrence date/time.
     - Event text when present.
     - Actor display name or actor type.
   - This is audit history, not an editable discussion thread.

#### Manager update panel

The page has an update area visible differently by role.

**For viewers:**

- Explain that they have view-only access and must ask a manager to update the report.

**For managers and the administrator:**

- Explain that status changes and notes are saved in the history.
- Required controls:
  1. **Status** select.
     - First option retains the current status.
     - Remaining options include every lifecycle status.
  2. **Internal note** multi-line text area, optional.
  3. **Resolution note** multi-line text area.
     - Optional generally.
     - Required when selecting Resolved or Closed, unless a resolution note already exists.
  4. **Canonical report reference** text input, optional.
     - Expected format: `RPT-YYYYMMDD-XXXXXXXX`.
     - Supplying a valid canonical reference marks the current report as Duplicate.
     - A report cannot be marked as a duplicate of itself.
  5. **Save update** primary action.
     - Pending state: “Saving…”.

### Screen H — Report not found

**Route:** attempted internal report detail route with an unknown/unavailable reference.  
**Audience:** Internal users.

#### Required content

- Internal-workspace context label.
- Heading: “Report not found”.
- Statement that the supplied reference does not exist or is no longer available.
- Back action to the report queue.

---

## 7. Access-directory administration

### Screen I — Access directory

**Route:** `/manage/access`  
**Audience:** Configured administrator only.

**Purpose:** Replace recurring environment-variable edits with a protected in-app directory for internal access and tester roster records.

### Important functional distinction

- **Internal team record:** Controls whether an email can receive a magic-link sign-in email and what internal role they receive.
- **Tester roster record:** Is private administrative roster data only. It does not create an account, does not grant internal access, and does not restrict access to the public report form.

#### Required header controls

- Brand/workspace link to report queue.
- “Report queue” navigation link.
- Theme control.
- Signed-in administrator display name.
- Sign out.

#### Required page content

1. **Page framing**
   - Administrator-only context label.
   - Heading: “Access directory”.
   - Explanation that the page controls internal sign-in access and maintains a private tester roster.
   - Explicit warning that removing an internal record revokes access immediately.

2. **Success and error feedback**
   - Success notice after records are added, updated, or removed.
   - Error alert when a record cannot be saved.

3. **Add a person form**
   - **Email address** — required email field.
   - **Name** — optional text field.
   - **Record type** select:
     - Tester roster
     - Internal team
   - **Internal role** select:
     - Not applicable
     - Viewer
     - Manager
   - Helper text that an internal role is required only for internal team members.
   - “Add person” action.
   - Validation rules to preserve:
     - A valid email address is required.
     - An Internal team record must have Viewer or Manager selected.
     - A Tester roster record cannot have an internal role.
     - Email addresses are normalised for matching.

4. **Directory list**
   - Total record count.
   - Includes active and removed/deactivated records.
   - Each record must show:
     - Name when supplied; otherwise email serves as the primary identity.
     - Email address.
     - Record type: Internal or Tester.
     - Internal role for internal records: Viewer or Manager.
     - Removed status for deactivated records.
   - Every record is expandable to expose editing controls.

5. **Expanded record editor**
   - The same editable fields as the add form:
     - Email address.
     - Name.
     - Record type.
     - Internal role.
   - “Save changes” action.
   - For active records only: “Remove from active directory” action.
   - Removal does not erase audit history. It deactivates the record; this immediately blocks internal sign-in for internal-team records and keeps the entry visible as removed.

### Screen J — Access directory denied

**Route:** `/manage/access` when a viewer or manager tries to enter it.  
**Audience:** Signed-in non-administrator.

#### Required content

- Access-restricted context label.
- Heading: “Access directory unavailable”.
- Clear statement that only the configured administrator can manage internal and tester email records.
- Back action to the report queue.
- Sign-out control remains available in the internal header.

---

## 8. Permission matrix

| Capability | Public tester | Viewer | Manager | Administrator |
| --- | ---: | ---: | ---: | ---: |
| Submit a public report | Yes | Yes | Yes | Yes |
| Attach files to a public report | Yes | Yes | Yes | Yes |
| View internal queue | No | Yes | Yes | Yes |
| Search/filter queue | No | Yes | Yes | Yes |
| View report details and private attachments | No | Yes | Yes | Yes |
| View/download/share internal attachment links | No | Yes | Yes | Yes |
| Change report status | No | No | Yes | Yes |
| Add internal/resolution notes | No | No | Yes | Yes |
| Mark duplicate | No | No | Yes | Yes |
| Manage access directory | No | No | No | Yes |

---

## 9. Functional and content constraints for the redesign

1. Keep the system server-rendered and web-based; no separate client application is required.
2. Do not remove the public no-account reporting path.
3. Do not make a feedback type, attachment, notes, name, or contact method mandatory.
4. Do not expose internal status/history/attachments to a public reporter.
5. Do not remove the report reference from the success screen.
6. Do not remove the public privacy/help content.
7. Do not remove private attachment preview, View, Download, or Share actions.
8. Do not remove role distinctions between viewer, manager, and administrator.
9. Do not remove required resolution-note enforcement for Resolved and Closed states.
10. Do not remove duplicate linking or turn duplicates into deleted records.
11. Do not remove the administrator-only restriction from the access directory.
12. Do not turn tester-roster records into a public contact directory.
13. Preserve the current fields, labels, choices, validation, actions, and route-level functionality even if their visual placement changes.
14. Preserve mobile usability for the public form and attachment picker.
15. Preserve accessibility: visible labels, error text near fields, focus management after errors, keyboard access, descriptive actions, and theme support.

---

## 10. What the design agent should deliver

The design agent should redesign all screens and their important states, while treating the above content and controls as fixed product requirements.

At minimum, provide final layouts for:

1. Public report form — default, attachment-selected, validation-error, and submitting states.
2. Public submission confirmation.
3. Public reporting/privacy information page.
4. Internal sign-in — default, email-sent, and error states.
5. Authentication completion / error state.
6. Internal report queue — populated, filtered, and no-results states.
7. Report detail — viewer mode, manager mode, with evidence, and without attachments.
8. Attachment evidence presentation for image, video, PDF, and non-previewable file states.
9. Access directory — populated, empty, expanded-record editor, success notice, and validation-error states.
10. Access denied and report-not-found states.
11. Responsive equivalents for the public form and the internal workspace.
12. Both supported themes.

The resulting design should preserve the product’s core distinction:

- **Public side:** “Tell us what you found.”
- **Internal side:** a calm, efficient workspace for reviewing and resolving what was reported.
