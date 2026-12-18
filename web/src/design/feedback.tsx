import { Tooltip as TooltipPrimitive } from 'radix-ui'
import type { ComponentProps, ReactElement, ReactNode } from 'react'
import { Toaster as Sonner } from 'sonner'
import { cn } from './cn'

export { toast } from 'sonner'

export function Toaster() {
  return <Sonner position="bottom-right" toastOptions={{ className: 'font-sans' }} />
}

export const TooltipProvider = TooltipPrimitive.Provider

export function Tooltip({ content, children }: { content: ReactNode; children: ReactElement }) {
  return (
    <TooltipPrimitive.Root>
      <TooltipPrimitive.Trigger asChild>{children}</TooltipPrimitive.Trigger>
      <TooltipPrimitive.Portal>
        <TooltipPrimitive.Content sideOffset={6} className="z-50 max-w-xs rounded bg-ink px-2 py-1 text-xs text-white">
          {content}
        </TooltipPrimitive.Content>
      </TooltipPrimitive.Portal>
    </TooltipPrimitive.Root>
  )
}

export function Skeleton({ className, ...props }: ComponentProps<'div'>) {
  return <div aria-hidden className={cn('animate-pulse rounded bg-sunken', className)} {...props} />
}

export function EmptyState({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="rounded-lg border border-dashed border-line px-6 py-12 text-center">
      <p className="font-medium">{title}</p>
      {children && <div className="mx-auto mt-1 max-w-md text-sm text-muted">{children}</div>}
    </div>
  )
}

/** Neutral card shown in a slot until its owner ships the real component. */
export function ComingSoon({ title }: { title: string }) {
  return (
    <section className="rounded-lg border border-dashed border-line p-4 text-sm">
      <h2 className="font-semibold">{title}</h2>
      <p className="mt-1 text-muted">Coming soon</p>
    </section>
  )
}
