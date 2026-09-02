# Unified Block Planning System — Design System

This document outlines the core design tokens, color palettes, and typographic scales for the frontend application. If you want to redesign the UI from scratch or tweak the current look, use these tokens as your source of truth.

## 1. Color Palette (Modern Premium Clean)

The application uses a crisp, high-contrast palette aimed at enterprise utility and readability. All colors are defined in `tailwind.config.js`.

### Backgrounds & Surfaces
| Token | Hex Value | Tailwind Class | Usage |
|---|---|---|---|
| **Paper** | `#F8FAFC` (Slate 50) | `bg-paper` | The absolute bottom-most layer. The main body background. |
| **Panel** | `#FFFFFF` (White) | `bg-panel` | Raised surfaces, cards, modals, and input fields. |

### Text & Typography
| Token | Hex Value | Tailwind Class | Usage |
|---|---|---|---|
| **Ink** | `#0F172A` (Slate 900) | `text-ink` | Primary text. Headings, critical data, and active states. |
| **Steel** | `#64748B` (Slate 500) | `text-steel` | Secondary text. Labels, placeholders, and subtle descriptions. |

### Brand & Interactive (Rail)
Used for primary buttons, active navigation states, and focus rings.
| Token | Hex Value | Tailwind Class | Usage |
|---|---|---|---|
| **Rail (Default)** | `#3B82F6` (Blue 500) | `bg-rail` / `text-rail` | Primary buttons, active icons, important links. |
| **Rail Dark** | `#1D4ED8` (Blue 700) | `bg-rail-dark` / `text-rail-dark` | Hover states for primary buttons, high-contrast active text. |
| **Rail Light** | `#DBEAFE` (Blue 100) | `bg-rail-light` / `text-rail-light` | Very subtle background highlights (e.g., active sidebar items). |

### Semantic Signals
Strictly used for data states, never for decoration.
| Token | Hex Value | Tailwind Class | Meaning |
|---|---|---|---|
| **Signal Red** | `#EF4444` | `text-signal-red` | Blocked, Critical, Error, Overdue |
| **Signal Amber** | `#F59E0B` | `text-signal-amber` | Warning, Caution, Pending |
| **Signal Green** | `#10B981` | `text-signal-green` | Clear, Approved, Optimal |
| **Signal Blue** | `#3B82F6` | `text-signal-blue` | Rerouted, Informational |

### Structural
| Token | Hex Value | Tailwind Class | Usage |
|---|---|---|---|
| **Line** | `#E2E8F0` (Slate 200) | `border-line` | Subtle borders for panels, table rows, and input outlines. |

---

## 2. Typography

We utilize clean, modern typefaces to ensure maximum readability for dense data tables.

- **Display**: `'Space Grotesk', sans-serif` — Used for page titles, major headers, and branding (e.g., `font-display`).
- **Sans (Body)**: `'Inter', sans-serif` — Used for all standard UI text, paragraphs, and labels.
- **Mono (Tabular)**: `'IBM Plex Mono', monospace` — Strictly used for numbers, IDs, and timestamps to ensure tabular alignment (e.g., `font-mono`).

---

## 3. Shadows & Depth

We avoid heavy glassmorphism or muddy drop-shadows. Depth is created via subtle, crisp shadows.

| Token | CSS Value | Usage |
|---|---|---|
| **Shadow Panel** | `0 1px 3px 0 rgba(0,0,0,0.05), 0 1px 2px -1px rgba(0,0,0,0.05)` | Default shadow for all cards, panels, and floating elements. |
| **Shadow Glow** | `0 0 20px rgba(59,130,246,0.2)` | Accent glow for primary CTA buttons (e.g., "Execute AI Optimization"). |

---

## 4. How to Edit from Scratch

If you are redesigning from scratch, follow these steps:

1. **Update Tokens**: Open `frontend/tailwind.config.js`. Modify the `colors` or `boxShadow` objects. The entire app uses these semantic tokens (e.g., `bg-paper`, `text-ink`). Changing them there propagates globally.
2. **Global CSS overrides**: Open `frontend/src/index.css`. This is where base component classes like `.panel` and `.focusable` are defined using `@apply`.
3. **Component Tweaks**: The granular UI primitives (Inputs, Selects, Buttons, Dialogs) are located in `frontend/src/components/ui/`. If you want to change how all inputs look (e.g., rounding, border thickness), edit `frontend/src/components/ui/input.tsx`.

> **Note**: To ensure your changes are picked up during development, you may occasionally need to forcefully clear the Vite cache by running:
> ```bash
> rm -rf node_modules/.vite && npm run dev -- --force
> ```
