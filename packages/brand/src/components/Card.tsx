import type { ReactNode } from 'react'

export interface CardProps {
  children: ReactNode
  className?: string
  glass?: boolean
  variant?: 'default' | 'glow'
}

export function Card({ children, className = '', glass = false, variant = 'default' }: CardProps) {
  const baseClass =
    'gilberto-card rounded-2xl border border-gilberto-border bg-gilberto-bg text-gilberto-text p-6 shadow-sm'
  const glassClass = glass ? 'gilberto-glass backdrop-blur-sm' : ''
  const variantClass = variant === 'glow' ? 'gilberto-glow' : ''
  const combinedClass = `${baseClass} ${glassClass} ${variantClass} ${className}`.trim()

  return <div className={combinedClass}>{children}</div>
}
