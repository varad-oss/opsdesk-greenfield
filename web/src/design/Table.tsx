import type { ComponentProps } from 'react'
import { cn } from './cn'

const STACKED = [
  'max-md:block max-md:[&_tbody]:block max-md:[&_thead]:sr-only',
  'max-md:[&_tbody_tr]:flex max-md:[&_tbody_tr]:flex-wrap max-md:[&_tbody_tr]:gap-x-5 max-md:[&_tbody_tr]:gap-y-2 max-md:[&_tbody_tr]:px-4 max-md:[&_tbody_tr]:py-3',
  'max-md:[&_tbody_td]:p-0',
].join(' ')

/**
 * With `stack`, rows turn into cards on narrow screens instead of scrolling sideways;
 * give each cell a `label` so its column name shows above the value there.
 */
export function Table({ className, stack, ...props }: ComponentProps<'table'> & { stack?: boolean }) {
  return (
    <div className="w-full overflow-x-auto">
      <table className={cn('w-full border-collapse text-left text-sm', stack && STACKED, className)} {...props} />
    </div>
  )
}

export function TableHead({ className, ...props }: ComponentProps<'th'>) {
  return (
    <th
      scope="col"
      className={cn(
        'sticky top-0 z-[1] h-9 border-b border-line bg-sunken px-3 text-xs font-medium whitespace-nowrap text-muted first:rounded-tl-lg last:rounded-tr-lg',
        className,
      )}
      {...props}
    />
  )
}

export function TableRow({ className, ...props }: ComponentProps<'tr'>) {
  return (
    <tr
      className={cn(
        'border-b border-line transition-colors duration-150 last:border-0 [tbody_&]:hover:bg-sunken/70 [tbody_&]:has-[a:focus-visible]:bg-accent-soft/50',
        className,
      )}
      {...props}
    />
  )
}

type CellProps = ComponentProps<'td'> & {
  /** The column name, shown above the value when a stacked table turns rows into cards. */
  label?: string
  /** In a stacked table, give this cell the full width of the card, first. */
  lead?: boolean
}

export function TableCell({ className, label, lead, ...props }: CellProps) {
  return (
    <td
      data-label={label}
      className={cn(
        'h-12 px-3 py-2.5 align-middle',
        label &&
          'max-md:before:block max-md:before:text-xs max-md:before:text-muted max-md:before:content-[attr(data-label)]',
        lead && 'max-md:order-first max-md:basis-full',
        'max-md:h-auto',
        className,
      )}
      {...props}
    />
  )
}
