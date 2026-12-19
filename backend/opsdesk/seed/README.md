# Flagship demo data

Machine 3 owns scenario assembly. After migrations, run `uv run python -m opsdesk.seed --scenario flagship` in `backend`. The command reads the normal OpsDesk database settings. Use a demo database with the owner role configured.

The command refreshes the four contract agencies, 14 identities, four bookings, eight named tickets, their history, and the SI 421 and Dubai feeds. `POST /api/v1/demo/reset` accepts `{"scenario":"flagship"}` from an admin. A refresh replaces the named ticket history and upserts the seeded bookings. It preserves unrelated rows. The CLI forwards `--archive-rows` to Cases, whose current seed hook ignores it.

Use `flagship(t0)` to reproduce a scenario at a fixed instant. Local hotel dates come from that instant in the hotel's time zone. The scenario references the existing IAM and Cases fixture definitions so every machine uses the same identifiers. Each module writes only its own schema. The booking transaction commits before Cases starts its own lookups. If that second stage fails, rerun the seed. It is safe to repeat.

The supply, knowledge and document sections describe future fixtures. Their seed hooks do not populate these tables yet.
