# Mobile navigation and keyboard focus audit

Baseline d5620d7: actual loopback Chromium with mobile/touch emulation and synthetic memory, at 320×568, 390×844, and 844×390. In every viewport, Enter on the Work navigation activated Work but left focus on the bottom navigation; next Tab went to the next nav button, not inside Work. Enter on the header brand (labelled home) left Work active and only changed the URL fragment to #home. This was a real route and keyboard reading-order defect.

The header brand is now a native button using the existing authenticated view navigation. Every keyboard/assistive-technology activation of a view moves focus to the active heading without forcing an additional scroll; the next Tab enters that view's first focusable control. Pointer/touch navigation retains its ordinary interaction. Headings are programmatically focusable, not extra tab stops. The actual tests verify Work heading → first enabled control, brand → Home heading, no spurious fragment, and visible focus outline. No API, queue, model, persistence or drawing architecture change.

Measured viewport geometry (CSS px, default zero safe-area env in this Chromium fixture):

| Viewport | Active view bottom | Bottom nav top / bottom | Minimum nav button size |
|---|---:|---:|---:|
| 320×568 | 501 | 509 / 568 | 57.6 × 44 |
| 390×844 | 777 | 785 / 844 | 69.2 × 44 |
| 844×390 | 331 | 335 / 390 | 139.2 × 44 |

Work, CORE/settings, Memory and Avatar/Home had no content/nav overlap at these sizes; rotated viewport retained the separation. Representative primary Work, CORE, memory and avatar controls were at least 44 CSS px high and wide; logout scrolled fully above nav. This is not a full WCAG/touch-target audit of every secondary control. The home view's small horizontal overflow is confined to the decorative orbit ring (3 px at 320); no interactive clipping observed in sampled controls, left unchanged. Reduced-motion mode suppressed decorative CSS animation and memory animation frames; navigating away released avatar GPU resources and stopped memory frames. Touch activation still worked after orientation changes.

Real iPhone/Safari, screen readers, on-screen keyboard behavior, actual notch/home-indicator safe-area insets, battery drain and assistive touch remain unverified. CSS safe-area padding was preserved; emulator reported base 6 px with zero simulated inset.
