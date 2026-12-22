import { X } from 'lucide-react'
import { Dialog as Primitive } from 'radix-ui'
import type { ReactNode } from 'react'
import { cn } from './cn'

export const Dialog = Primitive.Root
export const DialogTrigger = Primitive.Trigger
export const DialogClose = Primitive.Close

type Props = { title: string; description?: string; children: ReactNode; className?: string }

/** The title is required so that every dialog has an accessible name. */
export function DialogContent({ title, description, children, className }: Props) {
  return (
    <Primitive.Portal>
      <Primitive.Overlay className="fixed inset-0 z-40 bg-ink/40" />
      <Primitive.Content
        {...(description ? {} : { 'aria-describedby': undefined })}
        className={cn(
          'fixed top-1/2 left-1/2 z-50 max-h-[85vh] w-[min(32rem,calc(100vw-2rem))] -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-xl border border-line bg-surface p-6 shadow-overlay',
          className,
        )}
      >
        <Primitive.Title className="pr-8 text-xl font-semibold">{title}</Primitive.Title>
        {description && <Primitive.Description className="mt-1 text-sm text-muted">{description}</Primitive.Description>}
        <div className="mt-4">{children}</div>
        <Primitive.Close className="absolute top-4 right-4 rounded p-1 text-muted hover:bg-sunken" aria-label="Close">
          <X className="size-4" aria-hidden />
        </Primitive.Close>
      </Primitive.Content>
    </Primitive.Portal>
  )
}
