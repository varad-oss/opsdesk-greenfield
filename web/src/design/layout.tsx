import type { ComponentProps, ReactNode } from 'react'
import { cn } from './cn'

const WIDTH = {
  /** Queues, tables and workspaces: the whole content area. */
  full: '',
  /** Overviews and detail pages. */
  wide: 'max-w-[75rem]',
  /** Forms, lists to read and single conversations. */
  narrow: 'max-w-[47.5rem]',
}

/**
 * Every page sits in one of three widths, aligned to the content edge (not centred), so the page
 * does not jump sideways as you move through the sidebar.
 */
export function PageContainer({
  size = 'full',
  className,
  ...props
}: ComponentProps<'div'> & { size?: keyof typeof WIDTH }) {
  return <div className={cn('w-full', WIDTH[size], className)} {...props} />
}

/** A titled region of a page, without a border. Use Panel when the region needs one container. */
export function Section({
  title,
  description,
  action,
  children,
  className,
  headingLevel = 2,
  id,
}: {
  title?: ReactNode
  description?: ReactNode
  action?: ReactNode
  children: ReactNode
  className?: string
  headingLevel?: 2 | 3
  id?: string
}) {
  const Heading = headingLevel === 2 ? 'h2' : 'h3'
  return (
    <section className={cn('space-y-3', className)} aria-labelledby={title && id ? id : undefined}>
      {(title || action) && (
        <div className="flex items-end justify-between gap-4">
          <div className="min-w-0">
            {title && (
              <Heading id={id} className="text-base font-semibold text-ink">
                {title}
              </Heading>
            )}
            {description && <p className="mt-0.5 text-sm text-muted">{description}</p>}
          </div>
          {action && <div className="shrink-0 text-sm">{action}</div>}
        </div>
      )}
      {children}
    </section>
  )
}

/** The one bordered container of a region. Separate its parts with PanelPart, not with more borders. */
export function Panel({ className, ...props }: ComponentProps<'div'>) {
  return <div className={cn('rounded-lg border border-line bg-surface', className)} {...props} />
}

/** A part of a Panel, divided from the one above by a hairline. */
export function PanelPart({
  title,
  action,
  className,
  children,
}: {
  title?: ReactNode
  action?: ReactNode
  className?: string
  children: ReactNode
}) {
  return (
    <div className={cn('border-t border-line px-4 py-4 first:border-t-0', className)}>
      {(title || action) && (
        <div className="mb-3 flex items-center justify-between gap-3">
          {title && <h2 className="text-sm font-semibold text-ink">{title}</h2>}
          {action}
        </div>
      )}
      {children}
    </div>
  )
}

/** Key facts as label and value rows, with an optional action on a row (the GOV.UK summary list). */
export function DescriptionList({
  items,
  className,
}: {
  items: { label: string; value: ReactNode; action?: ReactNode; hint?: ReactNode }[]
  className?: string
}) {
  return (
    <dl className={cn('divide-y divide-line text-sm', className)}>
      {items.map((item) => (
        <div key={item.label} className="grid grid-cols-[7.5rem_1fr_auto] items-baseline gap-x-3 py-2 first:pt-0 last:pb-0">
          <dt className="text-meta text-muted">{item.label}</dt>
          <dd className="min-w-0 break-words text-ink">
            {item.value}
            {item.hint && <span className="block text-xs text-muted">{item.hint}</span>}
          </dd>
          <dd className="text-meta">{item.action}</dd>
        </div>
      ))}
    </dl>
  )
}

/** Label-over-value facts in a row, without boxes (a summary strip). */
export function FactStrip({
  items,
  className,
}: {
  items: { label: string; value: ReactNode; tone?: 'danger' | 'warning' }[]
  className?: string
}) {
  return (
    <dl className={cn('flex flex-wrap gap-x-8 gap-y-3', className)}>
      {items.map((item) => (
        <div key={item.label} className="min-w-0">
          <dt className="text-xs text-muted">{item.label}</dt>
          <dd
            className={cn(
              'mt-0.5 text-sm font-medium text-ink',
              item.tone === 'danger' && 'text-danger',
              item.tone === 'warning' && 'text-warning',
            )}
          >
            {item.value}
          </dd>
        </div>
      ))}
    </dl>
  )
}
