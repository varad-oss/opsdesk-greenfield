# `cases`

**Owner:** M2

Tickets, messages, timeline, linkage, intents and escalation (contract §8.3, §13).

Other modules import only `opsdesk.cases.public`.

## Linked tickets

`GET /tickets/{id}/linked` lists tickets of the same agency, the strongest reason first: `duplicate`, `same_booking`,
`case_group`, `same_agency_intent` (within 30 days). `manual` is in the contract but nothing creates it yet.

Duplicates come from the job `cases.find_duplicates` (`duplicates.py`), which compares text vectors after a ticket is
created or its text changes. They are a hint for people; nothing is merged.
