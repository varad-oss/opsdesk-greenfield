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
    <th scope="col" className={cn('border-b border-line px-3 py-2 text-xs font-medium text-muted', className)} {...props} />
  )
}

export function TableRow({ className, ...props }: ComponentProps<'tr'>) {
  return <tr className={cn('border-b border-line last:border-0 [tbody_&]:hover:bg-sunken', className)} {...props} />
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
        'px-3 py-2.5 align-top',
        label &&
          'max-md:before:block max-md:before:text-xs max-md:before:text-muted max-md:before:content-[attr(data-label)]',
        lead && 'max-md:order-first max-md:basis-full',
        className,
      )}
      {...props}
    />
  )
}
