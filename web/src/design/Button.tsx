import { cva, type VariantProps } from 'class-variance-authority'
import { Slot, Tooltip as TooltipPrimitive } from 'radix-ui'
import type { ComponentProps } from 'react'
import { cn } from './cn'

// Disabled buttons turn neutral instead of fading, so they read as "not yet", not as broken.
const styles = cva(
  'inline-flex shrink-0 items-center justify-center gap-2 rounded-md font-medium whitespace-nowrap transition-colors duration-150 disabled:cursor-not-allowed [&_svg]:size-4 [&_svg]:shrink-0',
  {
    variants: {
      variant: {
        primary:
          'bg-accent text-white hover:bg-accent-strong disabled:bg-sunken disabled:text-muted disabled:ring-1 disabled:ring-line disabled:ring-inset',
        secondary:
          'border border-line bg-surface text-ink shadow-raised hover:border-line-strong/60 hover:bg-sunken disabled:bg-surface disabled:text-muted disabled:shadow-none',
        ghost: 'text-ink hover:bg-sunken disabled:bg-transparent disabled:text-muted',
        danger:
          'bg-danger text-white hover:bg-danger/90 disabled:bg-sunken disabled:text-muted disabled:ring-1 disabled:ring-line disabled:ring-inset',
        link: 'text-accent underline-offset-4 hover:underline disabled:text-muted disabled:no-underline',
      },
      size: { sm: 'h-8 px-3 text-sm', md: 'h-9 px-4 text-sm', lg: 'h-11 px-5 text-base', icon: 'size-9' },
    },
    compoundVariants: [{ variant: 'link', className: 'h-auto px-0' }],
    defaultVariants: { variant: 'primary', size: 'md' },
  },
)

type Props = ComponentProps<'button'> &
  VariantProps<typeof styles> & {
    asChild?: boolean
    /** Shown in a tooltip while the button is disabled, so nobody has to guess why. */
    disabledReason?: string
  }

export function Button({ className, variant, size, asChild, disabledReason, type = 'button', ...props }: Props) {
  if (asChild) return <Slot.Root className={cn(styles({ variant, size }), className)} {...props} />
  const button = <button type={type} className={cn(styles({ variant, size }), className)} {...props} />
  if (!props.disabled || !disabledReason) return button
  // A disabled button gets no pointer or focus events, so the tooltip hangs on a focusable wrapper.
  // Its own provider lets it work outside the app's providers too, as in component tests.
  return (
    <TooltipPrimitive.Provider delayDuration={200}>
      <TooltipPrimitive.Root>
        <TooltipPrimitive.Trigger asChild>
          <span tabIndex={0} className="inline-flex rounded-md">
            {button}
          </span>
        </TooltipPrimitive.Trigger>
        <TooltipPrimitive.Portal>
          <TooltipPrimitive.Content
            sideOffset={6}
            className="z-50 max-w-xs rounded-md bg-ink px-2 py-1 text-xs text-white shadow-overlay"
          >
            {disabledReason}
          </TooltipPrimitive.Content>
        </TooltipPrimitive.Portal>
      </TooltipPrimitive.Root>
    </TooltipPrimitive.Provider>
  )
}

export const buttonStyles = styles
