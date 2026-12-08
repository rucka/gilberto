import type { ReactNode } from 'react'

export interface CalloutProps {
  type?: 'info' | 'warning' | 'tip'
  title?: string
  children: ReactNode
  className?: string
}

export function Callout({ type = 'info', title, children, className = '' }: CalloutProps) {
  const baseClass =
    'gilberto-callout rounded-lg p-4 border border-l-4 border-gilberto-border bg-gilberto-bg text-gilberto-text'

  const typeClasses = {
    info: 'border-l-gilberto-secondary',
    warning: 'border-l-gilberto-primary',
    tip: 'border-l-gilberto-muted',
  }

  const combinedClass = `${baseClass} ${type} ${typeClasses[type]} ${className}`.trim()

  return (
    <div className={combinedClass}>
      {title && <div className='font-semibold mb-2'>{title}</div>}
      <div>{children}</div>
    </div>
  )
}
