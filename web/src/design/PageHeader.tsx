import { ArrowLeft } from 'lucide-react'
import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { cn } from './cn'

type Props = {
  title: ReactNode
  /** One plain sentence: what this screen is for, or what is in front of you. */
  description?: ReactNode
  /** Buttons for the screen's main actions, primary first. */
  actions?: ReactNode
  /** Small status badges or facts that belong next to the title. */
  meta?: ReactNode
  /** A link back to the list this page came from. */
  back?: { to: string; label: string }
  className?: string
}

/** The top of every screen: one h1, a one-line purpose, and the screen's main actions. */
export function PageHeader({ title, description, actions, meta, back, className }: Props) {
  return (
    <div className={cn('mb-6', className)}>
      {back && (
        <Link
          to={back.to}
          className="mb-3 inline-flex items-center gap-1.5 rounded text-sm text-muted transition-colors duration-150 hover:text-ink"
        >
          <ArrowLeft aria-hidden className="size-4" />
          {back.label}
        </Link>
      )}
      <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
        <div className="min-w-0 max-w-3xl">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <h1 className="text-xl font-[650] tracking-tight break-words text-ink sm:text-2xl">{title}</h1>
            {meta}
          </div>
          {description && <p className="mt-1 text-sm text-muted">{description}</p>}
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </div>
    </div>
  )
}
