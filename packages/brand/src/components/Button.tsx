import type { ReactNode, ButtonHTMLAttributes, AnchorHTMLAttributes } from 'react'

type BaseProps = {
  variant?: 'primary' | 'secondary' | 'ghost' | 'outline'
  children: ReactNode
  className?: string
}

type AsButton = BaseProps &
  Omit<ButtonHTMLAttributes<HTMLButtonElement>, keyof BaseProps> & {
    as?: 'button'
  }

type AsAnchor = BaseProps &
  Omit<AnchorHTMLAttributes<HTMLAnchorElement>, keyof BaseProps> & {
    as: 'a'
  }

export type ButtonProps = AsButton | AsAnchor

export function Button(props: ButtonProps) {
  const { variant = 'primary', children, className = '', as: Tag, ...rest } = props

  const baseClass =
    'gilberto-button px-4 py-2 rounded-lg font-medium transition-all duration-200 motion-reduce:transition-none disabled:opacity-50 disabled:cursor-not-allowed focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-gilberto-primary focus-visible:ring-offset-2 focus-visible:ring-offset-gilberto-bg'

  const variantClasses = {
    primary: 'bg-gilberto-primary text-gilberto-primary-fg hover:opacity-90',
    secondary: 'bg-gilberto-secondary text-gilberto-secondary-fg hover:opacity-90',
    ghost:
      'bg-transparent text-gilberto-text border border-gilberto-border hover:bg-gilberto-border',
    outline:
      'bg-transparent text-gilberto-text border border-gilberto-primary hover:bg-gilberto-border',
  }

  const combinedClass = `${baseClass} ${variant} ${variantClasses[variant]} ${className}`.trim()

  if (Tag === 'a') {
    const anchorProps = rest as Omit<AnchorHTMLAttributes<HTMLAnchorElement>, keyof BaseProps>
    return (
      <a className={combinedClass} {...anchorProps}>
        {children}
      </a>
    )
  }

  const buttonProps = rest as Omit<ButtonHTMLAttributes<HTMLButtonElement>, keyof BaseProps>
  return (
    <button className={combinedClass} {...buttonProps}>
      {children}
    </button>
  )
}
