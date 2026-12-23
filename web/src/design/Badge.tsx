import { cva, type VariantProps } from 'class-variance-authority'
import type { ComponentProps } from 'react'
import { cn } from './cn'

// A state colour only. The action blue is never a badge colour, so the old "accent" tone renders as info,
// and "ok"/"warn" are kept as names for success/warning.
const styles = cva(
  'inline-flex h-5 items-center gap-1 rounded-md border px-1.5 text-xs font-medium whitespace-nowrap tabular-nums [&_svg]:size-3 [&_svg]:shrink-0',
  {
    variants: {
      tone: {
        neutral: 'border-neutral-line bg-neutral-soft text-neutral',
        info: 'border-info-line bg-info-soft text-info',
        accent: 'border-info-line bg-info-soft text-info',
        success: 'border-success-line bg-success-soft text-success',
        ok: 'border-success-line bg-success-soft text-success',
        warning: 'border-warning-line bg-warning-soft text-warning',
        warn: 'border-warning-line bg-warning-soft text-warning',
        danger: 'border-danger-line bg-danger-soft text-danger',
        dangerSolid: 'border-danger bg-danger text-white',
        plain: 'border-transparent bg-transparent px-0 text-muted',
      },
    },
    defaultVariants: { tone: 'neutral' },
  },
)

export type Tone = NonNullable<VariantProps<typeof styles>['tone']>

export function Badge({ className, tone, ...props }: ComponentProps<'span'> & { tone?: Tone }) {
  return <span className={cn(styles({ tone }), className)} {...props} />
}
