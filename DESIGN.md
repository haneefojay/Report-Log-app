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

Both Light and Dark modes are designed as first-class citizens with high contrast (WCAG AAA compliant for text, AA for UI components).

### Dark Palette (Default for Engineering Workspace):
- **Canvas / Background**: `#090d16` (Deep slate navy)
- **Subtle Surface**: `#0f172a`
- **Card / Elevated Surface**: `#131d31`
- **Border**: `rgba(255, 255, 255, 0.08)`
- **Border Strong / Interactive**: `rgba(255, 255, 255, 0.16)`
- **Primary Ink / Heading**: `#f8fafc`
- **Body Text**: `#cbd5e1`
- **Muted / Metadata Text**: `#64748b`

### Light Palette (Clean Editorial / Enterprise):
- **Canvas / Background**: `#f8fafc`
- **Surface**: `#ffffff`
- **Surface Subtle**: `#f1f5f9`
- **Border**: `#e2e8f0`
- **Primary Ink**: `#0f172a`
- **Body Text**: `#334155`
- **Muted Text**: `#64748b`

### Semantic Status Indicators:
- **New / Inbox**: Blue (`#3b82f6` bg: `rgba(59, 130, 246, 0.12)`)
- **In Triage / Investigating**: Amber (`#f59e0b` bg: `rgba(245, 158, 11, 0.12)`)
- **In Progress**: Violet (`#8b5cf6` bg: `rgba(139, 92, 246, 0.12)`)
- **Resolved**: Emerald (`#10b981` bg: `rgba(16, 185, 129, 0.12)`)
- **Closed / Won't Fix**: Slate (`#64748b` bg: `rgba(100, 116, 139, 0.12)`)
- **Duplicate**: Zinc (`#71717a` bg: `rgba(113, 113, 122, 0.12)`)

---

## 3. Typography Hierarchy

- **UI Sans Font**: Locally served Inter Variable (`font-sans`), falling back to system-ui.
- **Monospace Font**: JetBrains Mono / SFMono / Consolas (`font-mono`) for Report References (`RPT-20261115-A8F2K9`), API Keys, and technical diagnostics.
- **Scale**:
  - `Display / Page Hero`: 24px–28px, Bold (700), tight letter-spacing (-0.025em).
  - `Section Title`: 16px–18px, Semibold (600), tracking -0.015em.
  - `Card Header / Field Label`: 13px, Medium (500) or Semibold (600).
  - `Body Text`: 14px, Regular (400), line-height 1.5.
  - `Metadata / Badges / Captions`: 11px–12px, Medium (500), tabular numerals.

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
