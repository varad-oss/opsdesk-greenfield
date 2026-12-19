# Travel disruption detection

M3-08 and the disruption view in M3-14. The public travel routes, event shape and TypeScript client are unchanged. Apply `travel_0004` before starting the worker.

## Walkthrough

1. Load the flagship scenario and open **Disruptions** as Anita. The Dubai airspace advisory covers DXB and DWC. The list includes TBOH-418230 and TBOH-430115. It excludes the cancelled stay and the Singapore booking.
2. Filter by booking reference and expand the stay to inspect its dates, travellers and cancellation policy. A matching staff ticket links back to that alert. The exported `DisruptionBanner` takes no props.
3. The SI 421 status lookup returns the cancellation reason and a next-day rebooking option. One cancelled flight alone cannot trigger a cancellation cluster.
4. The escalation manager and operations lead can open the M1 `BulkPlanPanel` slot. Its current implementation is a placeholder. Detection never changes a booking.

## Rules and boundaries

- The seed runs the initial scan. The recurring job repeats every minute. A critical airport advisory is active from its start up to, but excluding, its end. A cancellation alert requires three distinct carrier, number and service date combinations reported at one airport in the preceding six hours. Reports exactly six hours old and future reports are excluded.
- Flight records carry airport codes internally. Advisory records carry the disruption kind. Confirmed segments match cancellation reports by service or advisories by airport and departure time. Confirmed hotel stays match by check-in date for cancellations and by check-in instant for advisories. The demo maps Dubai to DXB and DWC, Phuket to HKT and Singapore to SIN using city and time zone. This is a synthetic estimate of potential exposure.
- The unscoped system worker enumerates agency IDs, then reads each agency's confirmed items under that agency's row security. The global event contains a count and no booking references. The staff endpoint returns the current affected references. An expired window disappears on read. A corrected report or a withdrawn advisory retires the alert on the next scan.
- Scans share a transaction lock. Repeated scans update the affected list on the existing incident and emit `travel.disruption.detected` only when a new incident opens. Source and impact details are available through `GET /api/v1/travel/disruptions`.
