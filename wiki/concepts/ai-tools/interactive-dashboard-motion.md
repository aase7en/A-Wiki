---
type: concept
title: "Interactive Dashboard Motion Standard"
slug: interactive-dashboard-motion
tags: [dashboard, frontend, motion, data-visualization, accessibility, design-standard]
sources: []
created: 2026-12-26
updated: 2026-12-26
---

# Interactive Dashboard Motion Standard

> [wiki] A reusable, default design standard for KPI dashboards: meaningful number transitions and chronological chart reveals with truthful data, accessible presentation and lightweight rendering.

## Scope

Apply to new or redesigned dashboards containing metrics, bars, line/area charts or pie/donut charts. Motion is a presentation layer, not a data-processing step. It must not modify the source data, units, formulas, ordering, access controls, filters or provenance. Use synthetic fixtures for design and tests.

## Required patterns

| Pattern | Behavior |
|---|---|
| KPI count-up / count-down | Animate finite values from a defined initial value or previously displayed value to the exact target. Handle negatives, decreases and zero crossings; retain locale, precision, currency and unit. Missing values remain unavailable, never zero. |
| Line / area | Reveal real points in chronological order; preserve axes, timestamps, endpoint and underlying data. Never invent intermediate historical observations. |
| Bar | Grow from a truthful zero baseline, with negative bars below zero. Preserve series order and fixed domain during reveal. |
| Pie / donut | Reveal actual nonnegative slices in established order with a fixed denominator. Use a diverging visualization for signed data. Do not change totals to create visual effects. |

## Timing and lifecycle

- Initial reveal: 650–1100 ms; cubic ease-out, modest stagger, maximum 1.2 s for the complete dashboard.
- Trigger on first visible resolved data and genuine data changes only; do not replay on unchanged data, re-render or ordinary scrolling.
- Retarget smoothly from the currently displayed value; cancel superseded animations on data change, unmount, filtering or navigation.
- No looping, flashing or animation of a loading skeleton as if it were data. Alerts and actionable status must be immediately understandable.

## Accessibility and performance

- Respect `prefers-reduced-motion`: show the final state immediately; no motion is required to understand the data.
- Provide final accessible labels and a static truthful data table or equivalent; announce resolved data once, not every frame. Preserve keyboard interactions and focus.
- Prefer one shared animation/frame clock, native CSS/SVG transforms and clipping, or the chart/animation library already in use. Introduce an additional library only after a bounded benchmark establishes a real benefit.
- Update only the necessary visual nodes; clean up timers and observers. Keep diagrams and data usable on mobile and desktop.
- Programmatic video, explainers and offline 3D assets are separate deliverables, not automatic frontend dependencies.

## Acceptance checklist

- [ ] Final numbers, units and chart values exactly match resolved data; signed values and missing values are preserved.
- [ ] Positive/negative/decreasing/zero-crossing metrics, chronological reveal, stable axes and pie totals pass synthetic tests.
- [ ] Reduced motion, cancellation/retargeting, unchanged-data no-replay, keyboard and screen-reader behavior pass.
- [ ] Actual browser/visual QA at mobile (375px) and desktop (1024px) checks responsiveness, frame timing and cleanup.
- [ ] No unnecessary dependency, source-data mutation, private data exposure or regression in existing functionality.

A prototype test does not establish production integration. Record implementation-specific test results and approval separately.

## A-Wiki use

Load this concept during dashboard design intake and visual QA. Start from the project's existing chart components and motion primitives; keep implementation and ownership scoped. Do not make unrelated production changes to apply this standard.

## Related

- [[concepts/ai-tools/motion-patterns]]
- [[concepts/ai-tools/frontend-design-direction]]
- [[concepts/iot/dashboard-design]]
- [[synthesis/design-web-capability-hub]]
