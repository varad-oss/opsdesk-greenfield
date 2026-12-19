import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Bell } from 'lucide-react'
import { Popover } from 'radix-ui'
import { useState } from 'react'
import { Link } from 'react-router'
import { api, useSse } from '@/api/client'
import type { components } from '@/api/generated/platform'
import { Button } from '@/design'

type Notification = components['schemas']['Notification']
const KEY = ['notifications']
const SHOWN = 20
const time = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })

/** What happened to your tickets, newest first. It updates by itself. */
export function Notifications() {
  const client = useQueryClient()
  const [open, setOpen] = useState(false)
  const list = useQuery({
    queryKey: KEY,
    queryFn: async () => (await api.GET('/api/v1/notifications', { params: { query: { limit: SHOWN } } })).data!.items,
  })
  const read = useMutation({
    mutationFn: (ids: string[]) =>
      Promise.all(
        ids.map((id) =>
          api.POST('/api/v1/notifications/{notification_id}/read', { params: { path: { notification_id: id } } }),
        ),
      ),
    onSettled: () => client.invalidateQueries({ queryKey: KEY }),
  })
  useSse('/api/v1/events/stream', {
    'platform.notification.created': () => void client.invalidateQueries({ queryKey: KEY }),
  })
  const unread = list.data?.filter((item) => !item.read_at).map((item) => item.id) ?? []
  const count = unread.length === SHOWN ? `${SHOWN}+` : String(unread.length)

  return (
    <Popover.Root open={open} onOpenChange={setOpen}>
      <Popover.Trigger asChild>
        <Button
          variant="ghost"
          size="sm"
          className="relative"
          aria-label={unread.length ? `Notifications, ${count} unread` : 'Notifications'}
        >
          <Bell aria-hidden />
          {unread.length > 0 && (
            <span aria-hidden className="rounded-full bg-accent px-1.5 text-xs font-medium text-white tabular-nums">
              {count}
            </span>
          )}
        </Button>
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          align="end"
          sideOffset={8}
          collisionPadding={12}
          aria-label="Notifications"
          className="z-40 flex max-h-[min(28rem,70vh)] w-[min(24rem,calc(100vw-1.5rem))] flex-col overflow-hidden rounded-lg border border-line bg-surface text-sm shadow-xl"
        >
          <div className="flex min-h-12 items-center justify-between gap-3 border-b border-line px-4 py-2">
            <h2 className="font-semibold">Notifications</h2>
            {unread.length > 0 && (
              <Button variant="ghost" size="sm" disabled={read.isPending} onClick={() => read.mutate(unread)}>
                Mark all as read
              </Button>
            )}
          </div>
          {(list.error ?? read.error) && (
            <p role="alert" className="p-4 text-danger">
              {(list.error ?? read.error)!.message}
            </p>
          )}
          {list.data?.length === 0 && <p className="p-4 text-muted">Nothing yet</p>}
          <ul className="divide-y divide-line overflow-y-auto">
            {list.data?.map((item) => (
              <li key={item.id}>
                <Item
                  item={item}
                  onOpen={() => {
                    setOpen(false)
                    if (!item.read_at) read.mutate([item.id])
                  }}
                />
              </li>
            ))}
          </ul>
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  )
}

function Item({ item, onOpen }: { item: Notification; onOpen: () => void }) {
  const content = (
    <>
      <span className="flex items-baseline justify-between gap-3">
        <span className={item.read_at ? '' : 'font-semibold'}>
          {item.title}
          {!item.read_at && <span className="sr-only"> (unread)</span>}
        </span>
        <time className="shrink-0 text-xs text-muted" dateTime={item.created_at}>
          {time.format(new Date(item.created_at))}
        </time>
      </span>
      <span className="block break-words text-muted">{item.body}</span>
    </>
  )
  const style = `block px-4 py-3 ${item.read_at ? '' : 'bg-accent-soft'}`
  if (!item.link) return <div className={style}>{content}</div>
  return (
    <Link to={item.link} onClick={onOpen} className={`${style} hover:bg-sunken`}>
      {content}
    </Link>
  )
}
