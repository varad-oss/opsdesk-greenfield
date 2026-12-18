// Placeholders for the ticket workspace slots (contract section 15.2). Names and props are frozen.
import { ComingSoon } from '@/design'

export const BookingContextCard = (_: { bookingRef: string }) => <ComingSoon title="Booking" />
export const SideConversationsPanel = (_: { ticketId: string }) => <ComingSoon title="Side conversations" />
export const OperationsPanel = (_: { ticketId: string; bookingRef?: string }) => <ComingSoon title="Operations" />
export const DocumentList = (_: { ticketId?: string; sessionId?: string }) => <ComingSoon title="Documents" />
export const DisruptionBanner = (_: Record<string, never>) => <ComingSoon title="Disruptions" />
