import type { RequestHandler } from 'msw'

// Each module owner adds src/api/fixtures/<module>/handlers.ts exporting `handlers`.
const files = import.meta.glob<{ handlers: RequestHandler[] }>('../api/fixtures/*/handlers.ts', { eager: true })

export const handlers = Object.values(files).flatMap((file) => file.handlers)
