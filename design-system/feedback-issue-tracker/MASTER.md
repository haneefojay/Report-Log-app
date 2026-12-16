# Feedback & Issue Tracker — Design System

**Direction:** Precision workspace

The product should feel like a credible internal operations tool: composed, legible, and calm. Workspace screens must not use decorative gradients, glass effects, oversized rounded controls, or playful colour treatments. The public landing page (`/`) may use larger type and a quiet dotted texture, but keeps the same tokens and components.

## Visual language

- Style: restrained Swiss-inspired SaaS interface.
- Light canvas: `#FCF8FF`; primary ink: `#1B1B22`; action indigo: `#1F108E` (dark mode: `#C3C0FF`). Full tokens live in `tailwind.config.js`.
- Use the primary colour only for clear primary actions, links, focus, and selected/interactive states.
- Use semantic status colours only with visible status text.
- Surfaces are white with fine slate borders. Shadows are subtle and reserved for elevation or focus.
- Corners: 8px controls, 12px panels, 16px major surfaces.

## Typography

- Headlines: Alatsi. Interface and body: Instrument Sans. Report references and slugs: Red Hat Mono.
- Styles are precompiled with Tailwind (`npm run build:css`); never load Tailwind from a CDN.
- Body copy is 16px minimum. Use compact 12–14px metadata only when secondary.
- Use strong weight and spacing for hierarchy instead of oversized type or colour decoration.

## Layout

- Public reporting pages: 704px maximum content width, generous vertical rhythm, one clear primary action.
- Internal workspace: 1216px maximum width, compact data density, stable top header.
- Phone gutters: 12px; desktop gutters: 24px or more.
- Keep every control at least 44px high and allow long user-generated text to wrap.

## Components

- Buttons: blue filled primary; quiet bordered secondary; text links for tertiary actions.
- Inputs: white/surface fill, slate border, visible blue focus ring, persistent labels and helper text.
- Status: compact labelled pill, text always present, never colour-only.
- Queue rows: narrow border, minimal shadow, blue-border hover/focus feedback.
- Attachments: framed evidence surface with clearly labelled View, Download, and Share actions.

## Motion and accessibility

- Motion is limited to 160ms colour and shadow feedback; all non-essential motion is disabled for `prefers-reduced-motion`.
- Maintain 4.5:1 normal text contrast, visible keyboard focus, semantic native controls, and accessible labels.
- Design light and dark themes independently; do not invert colours mechanically. Respect the device preference by default and provide the visible Theme control for an explicit choice.

## Delivery checks

- No horizontal overflow at 375px, 768px, 1024px, or wide desktop.
- Test public reporting, queue filtering, detail updates, and attachment actions by keyboard and touch.
- Verify light/dark contrast and mobile Safari/Chrome layouts before release.
