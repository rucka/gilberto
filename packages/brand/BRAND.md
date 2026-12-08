# gilberto brand

Tone: alive, expressive, warmth + structure (not corporate/sterile).

Ported from `@pair/brand` (structure, component API, typography). Palette is gilberto's own.

## Palette

Warm amber primary, deep indigo secondary, warm off-white / near-black neutrals. Source of truth: `src/tokens/colors.ts`; `tokens.css` mirrors it (test-enforced).

| Token | Light | Dark | CSS variable |
| --- | --- | --- | --- |
| primary | `#B45309` | `#FBBF24` | `--gilberto-primary` |
| primary-fg | `#FFFFFF` | `#1C1917` | `--gilberto-primary-fg` |
| secondary | `#3730A3` | `#A5B4FC` | `--gilberto-secondary` |
| secondary-fg | `#FFFFFF` | `#1E1B4B` | `--gilberto-secondary-fg` |
| bg | `#FFFBF5` | `#15120F` | `--gilberto-bg` |
| text | `#1C1917` | `#FAF5EC` | `--gilberto-text` |
| muted | `#57534E` | `#A8A29E` | `--gilberto-muted` |
| border | `#E8DCC6` | `#3A332B` | `--gilberto-border` |

Dark values apply under the `.dark` class. No value equals pair blue `#0062FF` or teal `#00D1FF`.

## Accessibility

WCAG AA, computed in `src/tokens/colors.test.ts` for every text/background pair in both modes: text 4.5:1, primary/secondary on bg 3:1 (UI). Components are checked with axe in light and dark (Playwright ct).

## Typography

Plus Jakarta Sans (sans) and JetBrains Mono (mono), reused from pair. Variables `--font-sans`, `--font-mono`.

## Components

Button (primary, secondary, ghost, outline), Card (default, glass, glow), Callout (info, warning, tip), ThemeToggle, Icons. They read `--gilberto-*` variables only: no hex colors, no `dark:` variants. Motion respects `prefers-reduced-motion`. ThemeToggle renders a neutral placeholder until hydrated.

## Usage

```ts
// tailwind.config.ts
import { brandPreset } from '@gilberto/brand/tailwind-preset'
// CSS
import '@gilberto/brand/tokens.css'
```

Gallery: `pnpm --filter @gilberto/brand dev`.
