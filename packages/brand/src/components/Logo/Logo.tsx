export type LogoVariant = 'favicon' | 'navbar' | 'full'

export interface LogoProps {
  variant?: LogoVariant
  /** rendered height in px; width follows the variant's aspect ratio */
  size?: number
  className?: string
}

const MARK = 'M44 26A12 12 0 1 0 20 26A12 12 0 1 0 44 26M44 12V42Q44 52 32 52H22'

// viewBox [w, h], mark scale, wordmark x/y/font-size/letter-spacing (mirrors packages/brand/public/*.svg)
const LAYOUT = {
  favicon: { w: 64, h: 64, scale: 1 },
  navbar: { w: 176, h: 40, scale: 0.625, text: { x: 44, y: 29, size: 28, spacing: -0.5 } },
  full: { w: 380, h: 96, scale: 1.5, text: { x: 104, y: 70, size: 68, spacing: -1.5 } },
} as const

export function Logo({ variant = 'navbar', size, className = '' }: LogoProps) {
  const l = LAYOUT[variant]
  const text = 'text' in l ? l.text : null
  const height = size ?? l.h
  const width = Math.round((height * l.w) / l.h)

  return (
    <svg
      xmlns='http://www.w3.org/2000/svg'
      viewBox={`0 0 ${l.w} ${l.h}`}
      width={width}
      height={height}
      role='img'
      aria-label='gilberto'
      className={`gilberto-logo ${className}`.trim()}
    >
      <g transform={`scale(${l.scale})`}>
        <path
          data-logo-mark=''
          className='gilberto-logo-mark'
          d={MARK}
          fill='none'
          stroke='var(--gilberto-primary)'
          strokeWidth={7}
          strokeLinecap='round'
          strokeLinejoin='round'
        />
      </g>
      {text && (
        <text
          x={text.x}
          y={text.y}
          fontSize={text.size}
          fontWeight={700}
          letterSpacing={text.spacing}
          fill='var(--gilberto-text)'
          style={{ fontFamily: 'var(--font-sans)' }}
        >
          gilberto
        </text>
      )}
    </svg>
  )
}
