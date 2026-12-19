# `sla`

**Owner:** M2

Due times from priority, LCD and check-in; at-risk and breached states (contract §13).

Other modules import only `opsdesk.sla.public`.

- `public.py`: the policies and the due-time rules. Pure functions; `cases/repository.py` repeats the state in SQL.
- `evaluator.py`: announces tickets that became at risk or breached, every minute and after each ticket change.
