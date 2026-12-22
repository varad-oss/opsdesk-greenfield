import { Inbox, type LucideIcon } from 'lucide-react'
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
        <TooltipPrimitive.Content
          sideOffset={6}
          className="z-50 max-w-xs rounded-md bg-ink px-2 py-1 text-xs text-white shadow-overlay"
        >
          {content}
        </TooltipPrimitive.Content>
      </TooltipPrimitive.Portal>
    </TooltipPrimitive.Root>
  )
}

export function Skeleton({ className, ...props }: ComponentProps<'div'>) {
  return <div aria-hidden className={cn('animate-pulse rounded-md bg-sunken', className)} {...props} />
}

type EmptyProps = {
  title: string
  /** Why it is empty, in one sentence. */
  children?: ReactNode
  /** The next step, usually one button or link. */
  action?: ReactNode
  icon?: LucideIcon
  /** `compact` is one line, for rails and secondary regions. */
  size?: 'regular' | 'compact'
  className?: string
}

/** An empty region says why it is empty and what to do next, without taking over the screen. */
export function EmptyState({ title, children, action, icon: Icon = Inbox, size = 'regular', className }: EmptyProps) {
  if (size === 'compact')
    return (
      <div className={cn('flex items-start gap-2.5 py-1 text-sm', className)}>
        <Icon aria-hidden className="mt-0.5 size-4 shrink-0 text-muted" />
        <div className="min-w-0">
          <p className="font-medium text-ink">{title}</p>
          {children && <div className="text-muted">{children}</div>}
          {action && <div className="mt-2">{action}</div>}
        </div>
      </div>
    )
  return (
    <div className={cn('flex flex-col items-center px-6 py-10 text-center', className)}>
      <span className="grid size-10 place-items-center rounded-full bg-sunken text-muted">
        <Icon aria-hidden className="size-5" />
      </span>
      <p className="mt-3 font-medium text-ink">{title}</p>
      {children && <div className="mt-1 max-w-md text-sm text-muted">{children}</div>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  )
}

/** Neutral card shown in a slot until its owner ships the real component. */
export function ComingSoon({ title }: { title: string }) {
  return <EmptyState size="compact" title={title}>Coming soon</EmptyState>
}
