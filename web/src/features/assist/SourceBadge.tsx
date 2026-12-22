import { Badge, policyLabel } from '@/design'
import { SOURCE_STYLE } from './board'
import type { SourceRef } from './types'

export function SourceBadge({ source }: { source: SourceRef }) {
  const style = SOURCE_STYLE[source.kind]
  const title = `${style.authorityLabel} · ${source.ref} · as of ${new Date(source.as_of).toLocaleString('en-IN')}`
  // Policy sources arrive as "refund.sla.days · v2 · effective …": show the rule's name, keep the rest in the title.
  const [head = source.label] = source.label.split(' · ')
  const named = policyLabel(head)
  const chip = (
    <Badge tone={style.tone} title={title}>
      {named !== head ? named : source.label}
    </Badge>
  )
  if (!source.url || !/^https?:/.test(source.url)) return chip
  return (
    <a href={source.url} target="_blank" rel="noreferrer" className="hover:underline">
      {chip}
    </a>
  )
}
