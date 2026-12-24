import { cn } from './cn'

const TONES = {
  /** On a blue band: the sign-in panel and the public footer. */
  band: { tile: 'fill-white', ticket: 'fill-brand-orange', check: 'stroke-white' },
  /** On white or the light canvas. */
  light: { tile: 'fill-brand-blue', ticket: 'fill-white', check: 'stroke-brand-orange' },
}

/**
 * The OpsDesk mark: a ticket with a tick on it, for "resolved, not just ticketed".
 * Decorative: always sits beside the word OpsDesk, so it is hidden from screen readers.
 */
export function LogoMark({ tone = 'light', className }: { tone?: keyof typeof TONES; className?: string }) {
  const colours = TONES[tone]
  return (
    <svg viewBox="0 0 32 32" aria-hidden focusable="false" className={cn('size-7 shrink-0', className)}>
      <rect width="32" height="32" rx="7" className={colours.tile} />
      <path
        className={colours.ticket}
        d="M9 9H23a2 2 0 0 1 2 2V14a2 2 0 0 0 0 4V21a2 2 0 0 1-2 2H9a2 2 0 0 1-2-2V18a2 2 0 0 0 0-4V11a2 2 0 0 1 2-2Z"
      />
      <path
        className={colours.check}
        d="M11.8 16.2l2.9 2.8 5.6-5.8"
        fill="none"
        strokeWidth="2.2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}
