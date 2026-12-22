import { Check, ChevronDown, CircleX, FileUp, MoreHorizontal } from 'lucide-react'
import { DropdownMenu } from 'radix-ui'
import { useId, useRef, useState, type ComponentProps, type DragEvent, type ReactNode } from 'react'
import { Button } from './Button'
import { cn } from './cn'

/* ---------- Menu: overflow actions and small pickers ---------- */

export const Menu = DropdownMenu.Root
export const MenuTrigger = DropdownMenu.Trigger

export function MenuContent({ className, ...props }: ComponentProps<typeof DropdownMenu.Content>) {
  return (
    <DropdownMenu.Portal>
      <DropdownMenu.Content
        align="end"
        sideOffset={6}
        className={cn('z-50 min-w-48 rounded-lg border border-line bg-surface p-1 text-sm shadow-overlay', className)}
        {...props}
      />
    </DropdownMenu.Portal>
  )
}

export function MenuItem({ className, tone, ...props }: ComponentProps<typeof DropdownMenu.Item> & { tone?: 'danger' }) {
  return (
    <DropdownMenu.Item
      className={cn(
        'flex cursor-pointer items-center gap-2 rounded-md px-2.5 py-2 outline-none select-none data-[disabled]:cursor-not-allowed data-[disabled]:text-muted data-[highlighted]:bg-sunken [&_svg]:size-4 [&_svg]:text-muted',
        tone === 'danger' && 'text-danger [&_svg]:text-danger',
        className,
      )}
      {...props}
    />
  )
}

export function MenuRadioGroup(props: ComponentProps<typeof DropdownMenu.RadioGroup>) {
  return <DropdownMenu.RadioGroup {...props} />
}

export function MenuRadioItem({ className, children, ...props }: ComponentProps<typeof DropdownMenu.RadioItem>) {
  return (
    <DropdownMenu.RadioItem
      className={cn(
        'flex cursor-pointer items-center gap-2 rounded-md py-2 pr-2.5 pl-8 outline-none select-none data-[highlighted]:bg-sunken relative',
        className,
      )}
      {...props}
    >
      <DropdownMenu.ItemIndicator className="absolute left-2.5">
        <Check aria-hidden className="size-4 text-accent" />
      </DropdownMenu.ItemIndicator>
      {children}
    </DropdownMenu.RadioItem>
  )
}

export function MenuLabel({ className, ...props }: ComponentProps<typeof DropdownMenu.Label>) {
  return <DropdownMenu.Label className={cn('px-2.5 pt-1.5 pb-1 text-xs text-muted', className)} {...props} />
}

export function MenuSeparator() {
  return <DropdownMenu.Separator className="my-1 h-px bg-line" />
}

/** The "⋯" button that opens rarely used or destructive actions. */
export function OverflowMenu({ label = 'More actions', children }: { label?: string; children: ReactNode }) {
  return (
    <Menu>
      <MenuTrigger asChild>
        <Button variant="secondary" size="icon" aria-label={label}>
          <MoreHorizontal aria-hidden />
        </Button>
      </MenuTrigger>
      <MenuContent>{children}</MenuContent>
    </Menu>
  )
}

/* ---------- Avatar ---------- */

const AVATAR_TINTS = ['bg-info-soft text-info', 'bg-success-soft text-success', 'bg-warning-soft text-warning', 'bg-neutral-soft text-neutral', 'bg-accent-soft text-accent-strong']

/** Initials on a tint picked from the name, so the same person always looks the same. */
export function Avatar({ name, size = 'md', className }: { name: string; size?: 'sm' | 'md'; className?: string }) {
  const words = name.trim().split(/\s+/)
  const initials = (words.length > 1 ? words[0][0] + words[words.length - 1][0] : name.slice(0, 2)).toUpperCase()
  const tint = AVATAR_TINTS[[...name].reduce((sum, c) => sum + c.charCodeAt(0), 0) % AVATAR_TINTS.length]
  return (
    <span
      aria-hidden
      className={cn(
        'inline-grid shrink-0 place-items-center rounded-full font-semibold',
        size === 'sm' ? 'size-6 text-xs' : 'size-8 text-xs',
        tint,
        className,
      )}
    >
      {initials}
    </span>
  )
}

/* ---------- Stepper ---------- */

export type StepState = 'done' | 'current' | 'waiting' | 'failed' | 'upcoming'

/** Progress through named steps. Collapsed, it reads "Step 7 of 10 · Waiting for consent". */
export function Stepper({
  steps,
  defaultOpen = false,
  label = 'Progress',
}: {
  steps: { label: string; state: StepState }[]
  defaultOpen?: boolean
  label?: string
}) {
  const [open, setOpen] = useState(defaultOpen)
  const id = useId()
  const currentIndex = Math.max(
    steps.findIndex((s) => s.state === 'current' || s.state === 'waiting' || s.state === 'failed'),
    steps.filter((s) => s.state === 'done').length - 1,
  )
  const current = steps[currentIndex]
  const done = steps.every((s) => s.state === 'done')
  return (
    <div>
      <button
        type="button"
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        aria-controls={id}
        className="flex w-full items-center justify-between gap-3 rounded-md text-left text-sm"
      >
        <span>
          <span className="text-muted">{label}: </span>
          <span className="font-medium text-ink">
            {done ? 'All steps complete' : `Step ${currentIndex + 1} of ${steps.length} · ${current?.label ?? ''}`}
          </span>
        </span>
        <ChevronDown aria-hidden className={cn('size-4 text-muted transition-transform duration-200', open && 'rotate-180')} />
      </button>
      <div className="mt-2 flex gap-1" aria-hidden>
        {steps.map((step) => (
          <span
            key={step.label}
            className={cn(
              'h-1 flex-1 rounded-full',
              step.state === 'done' && 'bg-accent',
              (step.state === 'current' || step.state === 'waiting') && 'bg-accent/50',
              step.state === 'failed' && 'bg-danger',
              step.state === 'upcoming' && 'bg-line',
            )}
          />
        ))}
      </div>
      {open && (
        <ol id={id} className="mt-3 space-y-1.5 text-sm">
          {steps.map((step) => (
            <li key={step.label} className="flex items-center gap-2.5">
              <span
                className={cn(
                  'grid size-5 shrink-0 place-items-center rounded-full border',
                  step.state === 'done' && 'border-accent bg-accent text-white',
                  (step.state === 'current' || step.state === 'waiting') && 'border-accent text-accent',
                  step.state === 'failed' && 'border-danger bg-danger text-white',
                  step.state === 'upcoming' && 'border-line text-muted',
                )}
              >
                {step.state === 'done' ? <Check className="size-3" aria-hidden /> : step.state === 'failed' ? <CircleX className="size-3" aria-hidden /> : null}
              </span>
              <span className={cn(step.state === 'upcoming' ? 'text-muted' : 'text-ink', step.state === 'current' && 'font-medium')}>
                {step.label}
              </span>
              <span className="sr-only">
                {{ done: 'done', current: 'in progress', waiting: 'waiting', failed: 'failed', upcoming: 'not started' }[step.state]}
              </span>
            </li>
          ))}
        </ol>
      )}
    </div>
  )
}

/* ---------- Disclosure ---------- */

/** A titled region that opens and closes. Use it for evidence, technical details and long lists. */
export function Disclosure({
  title,
  count,
  defaultOpen = false,
  children,
  className,
}: {
  title: ReactNode
  count?: number
  defaultOpen?: boolean
  children: ReactNode
  className?: string
}) {
  const [open, setOpen] = useState(defaultOpen)
  const id = useId()
  return (
    <div className={className}>
      <button
        type="button"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen(!open)}
        className="flex w-full items-center gap-2 rounded-md py-1 text-left text-sm font-medium text-ink"
      >
        <ChevronDown aria-hidden className={cn('size-4 text-muted transition-transform duration-200', !open && '-rotate-90')} />
        <span>{title}</span>
        {count !== undefined && <span className="text-xs font-normal text-muted tabular-nums">{count}</span>}
      </button>
      {open && (
        <div id={id} className="mt-2">
          {children}
        </div>
      )}
    </div>
  )
}

/* ---------- FileDrop ---------- */

/** A drop zone that replaces the native file input. It reports the chosen file; uploading stays with the caller. */
export function FileDrop({
  accept,
  hint,
  onFile,
  file,
  disabled,
  label = 'Choose a file',
}: {
  accept: string
  hint: string
  onFile: (file: File | null) => void
  file: File | null
  disabled?: boolean
  label?: string
}) {
  const input = useRef<HTMLInputElement>(null)
  const [over, setOver] = useState(false)
  const take = (event: DragEvent) => {
    event.preventDefault()
    setOver(false)
    if (!disabled && event.dataTransfer.files[0]) onFile(event.dataTransfer.files[0])
  }
  return (
    <div>
      <input
        ref={input}
        type="file"
        accept={accept}
        className="sr-only"
        aria-label={label}
        disabled={disabled}
        onChange={(event) => onFile(event.target.files?.[0] ?? null)}
      />
      {file ? (
        <div className="flex items-center justify-between gap-3 rounded-md border border-line bg-sunken px-3 py-2 text-sm">
          <span className="min-w-0 truncate">{file.name}</span>
          <button
            type="button"
            className="shrink-0 text-xs text-muted hover:text-ink"
            onClick={() => {
              onFile(null)
              if (input.current) input.current.value = ''
            }}
          >
            Remove
          </button>
        </div>
      ) : (
        <button
          type="button"
          disabled={disabled}
          onClick={() => input.current?.click()}
          onDragOver={(event) => {
            event.preventDefault()
            setOver(true)
          }}
          onDragLeave={() => setOver(false)}
          onDrop={take}
          className={cn(
            'flex w-full flex-col items-center gap-1 rounded-md border border-dashed border-line-strong/60 px-3 py-4 text-center text-sm transition-colors duration-150 hover:border-accent hover:bg-accent-soft/40 disabled:cursor-not-allowed disabled:bg-sunken disabled:text-muted',
            over && 'border-accent bg-accent-soft/60',
          )}
        >
          <FileUp aria-hidden className="size-5 text-muted" />
          <span className="font-medium text-ink">{label}</span>
          <span className="text-xs text-muted">{hint}</span>
        </button>
      )}
    </div>
  )
}
