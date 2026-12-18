import type { ComponentProps } from 'react'
import { cn } from './cn'

const field =
  'w-full rounded-md border border-line bg-surface px-3 text-sm placeholder:text-muted aria-invalid:border-danger disabled:opacity-50'

export function Input({ className, ...props }: ComponentProps<'input'>) {
  return <input className={cn(field, 'h-9', className)} {...props} />
}

export function Textarea({ className, ...props }: ComponentProps<'textarea'>) {
  return <textarea className={cn(field, 'min-h-24 py-2', className)} {...props} />
}

/** Native select: keyboard, mobile and screen-reader behaviour come from the browser. */
export function Select({ className, ...props }: ComponentProps<'select'>) {
  return <select className={cn(field, 'h-9', className)} {...props} />
}
