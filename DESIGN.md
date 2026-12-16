# DESIGN.md — Design System & Reference Architecture

## 1. Visual Direction & Design Philosophy

**Design Tone:** High-density, restrained, professional B2B engineering SaaS.  
**Mode:** Operate (for internal triage workspaces) & Read/Persuade (for tester submission portals).

### Reference Influences:
- **Linear**: Fluid keyboard-first navigation, sleek monospaced reference chips, clean status pills with indicator dots, muted borders, subtle hover transitions.
- **Sentry**: Compact diagnostic context panels, stacked exception and device details, rich filter search bars.
- **Intercom**: Clear distinction between public tester messages and internal private notes, chronological vertical conversation/audit history.
- **Clerk**: Seamless organization and workspace switcher dropdown, elegant team invitation modals, intuitive role permission badges.
- **Vercel**: Two-tier navigation header (Organization + Project context), monochromatic palette with high-contrast accents, tabbed workspace layout.
- **Stripe**: Clean data tables with tabular numeric alignment, zero layout shift, structured form fields with inline helper text and unambiguous validation states.

---

## 2. Color System & Semantic Tokens

The source of truth is `tailwind.config.js` (compiled into `app/static/app.css`; see the README). Tokens follow a Material-style naming scheme with separate `light-*` and `dark-*` families. Dark mode is class-based (`.dark` on `<html>`), defaults to the device preference, and can be switched with the theme toggle.

### Light palette (key tokens)
- **Primary / action**: `light-primary` `#1F108E` (deep indigo), on-primary `#FFFFFF`
- **Canvas**: `light-surface` `#FCF8FF`; cards `light-surface-container-lowest` `#FFFFFF`; subtle fills `light-surface-container-low` `#F6F2FC`
- **Ink**: `light-on-surface` `#1B1B22`; secondary text `light-on-surface-variant` `#464553`
- **Borders**: `light-outline-variant` `#C8C4D5`

### Dark palette (key tokens)
- **Primary / action**: `dark-primary` `#C3C0FF`, on-primary `#231691`
- **Canvas**: `dark-surface` `#13131A`; cards `dark-surface-container-low` `#1B1B22`
- **Ink**: `dark-on-surface` `#E4E1EB`; secondary text `dark-on-surface-variant` `#C8C4D5`
- **Borders**: `dark-outline-variant` `#464553`

### Semantic status colours
Defined once in `app/templates/components/status.html` (`status_pill`, `status_dot_class`) and used by the landing page, queue, and detail views. Status text is always visible; colour is never the only signal.
- **Active work** (New, Reviewing, In Progress): `info` blue
- **Resolved**: `success` green
- **Needs a decision** (Cannot Reproduce, Deferred): `warning` amber
- **Closed without change** (Closed, Duplicate, Won't Fix): neutral slate

---

## 3. Typography Hierarchy

Fonts are loaded from Google Fonts; icons use Material Symbols Outlined.

- **Display / headlines**: Alatsi (`font-display`, `font-headline`)
- **UI and body**: Instrument Sans (`font-title`, `font-body`, `font-label`)
- **Monospace**: Red Hat Mono (`font-mono`) for report references (`RPT-20261115-A8F2K9K1`), slugs, and technical diagnostics
- **Scale** (`fontSize` tokens): `display-lg` 36/44, `headline-lg` 24/32, `headline-md` 18/24, `title-lg` 16/22, `body-lg` 15/24, `body-md` 14/20, `body-sm` 13/18, `label-*` 11–13, `mono-*` 12–13. The marketing landing page uses larger one-off hero sizes.

---

## 4. Multi-Tenant Application Shell & Navigation

1. **Top Application Bar**:
   - Organization Switcher (Avatar + Org Name + Dropdown trigger).
   - Project Selector (Project Icon + Name).
   - Global Quick Search / Command Trigger (`⌘K`).
   - Theme Switcher (Dark / Light toggle).
   - User Account Menu (Avatar + Name + Role Badge + Sign Out).
2. **Sub-Navigation Tabs**:
   - `Reports Queue`: Filtered table and triage stream.
   - `Insights`: Resolution velocity and breakdown by OS/browser.
   - `Team & Directory`: Organization members, invitations, tester roster.
   - `Settings & API`: Project keys, public form configuration, webhooks.

---

## 5. Component Patterns

- **Tables**: Borderless interior rows with subtle dividers, sticky header, hover background tint, monospaced references with 1-click copy, and status badges with solid color indicator dots.
- **Detail View**: 2-column split layout. Left 65% for report description, reproduction steps, media gallery, and timeline. Right 35% for triage state machine, diagnostic metadata card, and internal notes.
- **Forms**: Persistent labels, concise helper text, clear required vs optional indicators, accessible error summaries.
