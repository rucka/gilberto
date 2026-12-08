// Brand palette: warm amber primary + deep indigo secondary, warm neutrals.
// Source of truth for tokens.css and the Tailwind preset (kept in sync by tests).

export const PALETTE_KEYS = [
  'primary',
  'primaryFg',
  'secondary',
  'secondaryFg',
  'bg',
  'text',
  'muted',
  'border',
] as const

export type PaletteKey = (typeof PALETTE_KEYS)[number]
export type Palette = Record<PaletteKey, string>

export const LIGHT: Palette = {
  primary: '#B45309',
  primaryFg: '#FFFFFF',
  secondary: '#3730A3',
  secondaryFg: '#FFFFFF',
  bg: '#FFFBF5',
  text: '#1C1917',
  muted: '#57534E',
  border: '#E8DCC6',
}

export const DARK: Palette = {
  primary: '#FBBF24',
  primaryFg: '#1C1917',
  secondary: '#A5B4FC',
  secondaryFg: '#1E1B4B',
  bg: '#15120F',
  text: '#FAF5EC',
  muted: '#A8A29E',
  border: '#3A332B',
}

/** kebab-case CSS variable name for a palette key, e.g. primaryFg -> --gilberto-primary-fg */
export const cssVar = (key: PaletteKey): string =>
  `--gilberto-${key.replace(/[A-Z]/g, c => `-${c.toLowerCase()}`)}`
