# `insights`

**Owner:** M2

Themes, trends, sample tickets and product links (contract §8.4).

- **Where themes come from.** `insights.recompute` runs every 15 minutes and on `POST /insights/recompute`. It sends
  the tickets of the last two weeks to `ai.public.extract_themes`, one agency at a time, and creates themes that do not
  exist yet. "Other" is dropped. The four themes contract §16.3 names come with the migration.
- **People win.** `ticket_theme` holds what the job assigned. A ticket with any other theme is left alone.
- **Counts.** A theme counts tickets raised in the last seven days. The trend compares that with the seven days before.
- **Product links** are references only. OpsDesk does not create or read the issue.

Other modules import only `opsdesk.insights.public`.
