import { useId, useState } from 'react'
import { Button, Dialog, DialogClose, DialogContent, DialogTrigger, Input, Select } from '@/design'
import { type ProductSystem, type Theme, useLinkProduct } from './api'

const SYSTEMS: Record<ProductSystem, string> = { jira: 'Jira', github: 'GitHub', url: 'Web address' }

/** The product work behind a theme. OpsDesk keeps the reference; it does not create or read the issue. */
export function ProductLink({ theme, canLink }: { theme: Theme; canLink: boolean }) {
  const [open, setOpen] = useState(false)
  const link = theme.product_link
  const label = link ? 'Change link' : 'Link product work'
  return (
    <div className="flex flex-wrap items-center gap-3 text-sm">
      {link &&
        (/^https?:\/\//.test(link.key_or_url) ? (
          <a href={link.key_or_url} target="_blank" rel="noreferrer" className="break-all text-accent underline">
            {link.key_or_url}
          </a>
        ) : (
          <span>{`${SYSTEMS[link.system]}: ${link.key_or_url}`}</span>
        ))}
      {canLink && (
        <Dialog open={open} onOpenChange={setOpen}>
          <DialogTrigger asChild>
            <Button variant="secondary" size="sm">
              {label}
            </Button>
          </DialogTrigger>
          <DialogContent title={label} description="Point to the issue where your product team works on this.">
            <LinkForm theme={theme} onDone={() => setOpen(false)} />
          </DialogContent>
        </Dialog>
      )}
    </div>
  )
}

function LinkForm({ theme, onDone }: { theme: Theme; onDone: () => void }) {
  const id = useId()
  const [system, setSystem] = useState<ProductSystem>(theme.product_link?.system ?? 'jira')
  const [target, setTarget] = useState(theme.product_link?.key_or_url ?? '')
  const save = useLinkProduct(theme.id)
  return (
    <form
      className="space-y-4"
      onSubmit={(event) => {
        event.preventDefault()
        save.mutate({ system, key_or_url: target.trim() }, { onSuccess: onDone })
      }}
    >
      <div className="space-y-1">
        <label htmlFor={`${id}-system`} className="text-sm font-medium">
          Where
        </label>
        <Select id={`${id}-system`} value={system} onChange={(e) => setSystem(e.target.value as ProductSystem)}>
          {Object.entries(SYSTEMS).map(([value, name]) => (
            <option key={value} value={value}>
              {name}
            </option>
          ))}
        </Select>
      </div>
      <div className="space-y-1">
        <label htmlFor={`${id}-target`} className="text-sm font-medium">
          Issue key or web address
        </label>
        <Input
          id={`${id}-target`}
          required
          maxLength={500}
          value={target}
          onChange={(event) => setTarget(event.target.value)}
        />
      </div>
      {save.error && (
        <p role="alert" className="text-sm text-danger">
          {save.error.message}
        </p>
      )}
      <div className="flex justify-end gap-2">
        <DialogClose asChild>
          <Button variant="ghost" size="sm">
            Cancel
          </Button>
        </DialogClose>
        <Button type="submit" size="sm" disabled={save.isPending || !target.trim()}>
          Save link
        </Button>
      </div>
    </form>
  )
}
