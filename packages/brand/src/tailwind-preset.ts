// Tailwind preset for the gilberto brand
// Consumers use: presets: [require('@gilberto/brand/tailwind-preset')]

import type { Config } from 'tailwindcss'

const brandPreset: Partial<Config> = {
  theme: {
    extend: {
      colors: {
        'gilberto-primary': 'var(--gilberto-primary)',
        'gilberto-primary-fg': 'var(--gilberto-primary-fg)',
        'gilberto-secondary': 'var(--gilberto-secondary)',
        'gilberto-secondary-fg': 'var(--gilberto-secondary-fg)',
        'gilberto-bg': 'var(--gilberto-bg)',
        'gilberto-text': 'var(--gilberto-text)',
        'gilberto-muted': 'var(--gilberto-muted)',
        'gilberto-border': 'var(--gilberto-border)',
      },
      fontFamily: {
        sans: ['Plus Jakarta Sans', 'system-ui', '-apple-system', 'sans-serif'],
        mono: ['JetBrains Mono', 'Courier New', 'monospace'],
      },
      borderRadius: {
        gilberto: '1rem',
        'gilberto-lg': '1.5rem',
        'gilberto-xl': '2rem',
      },
      transitionTimingFunction: {
        elastic: 'cubic-bezier(0.34, 1.56, 0.64, 1)',
      },
    },
  },
}

export { brandPreset }
export default brandPreset
