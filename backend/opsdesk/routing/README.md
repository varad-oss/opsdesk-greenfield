# `routing`

**Owner:** M2

Assigns tickets by region, priority, availability, skill and load, with a stated reason (contract §8.3).

Other modules import only `opsdesk.routing.public`.

- `rules.py`: who gets a ticket and why. Pure functions; start here to change the behaviour.
- `public.py`: collects the facts, assigns the ticket and stores the decision in one transaction.
- `events.py`: routes tickets raised by people. The assistant routes its own.

Desk hours (08:00 to 20:00 in the region's time) and the 24-hour urgency limit (`cases/rules.py`) are our assumptions.
