# Staging

One server runs the app, Postgres and Caddy, which serves HTTPS with a free Let's Encrypt certificate.

| | |
|---|---|
| Server | AWS Lightsail `opsdesk-staging-1`, Mumbai, 2 GB, fixed address `opsdesk-staging-ip` |
| Address | `https://opsdesk-tbo.duckdns.org`, a free DuckDNS name pointing at the fixed address. `https://<fixed address>.sslip.io` also works |
| Settings and secrets | `/opt/opsdesk/.env` on the server, written once by `setup.sh`. Not in the repository |
| Deploys | `.github/workflows/staging.yml`, on a `stable-*` tag or a manual run |

Each deploy builds the image, migrates the database and reloads the demo world with `deploy.sh`. Tickets that
people add on staging stay; the named demo tickets are reset.

To set up a new server: create it with Ubuntu 24.04, open ports 80 and 443, run `sudo bash setup.sh <address>`, then
set the repository secrets `STAGING_HOST`, `STAGING_URL`, `STAGING_SSH_KEY` and `STAGING_KNOWN_HOSTS`.

Staging uses `OPSDESK_EMBEDDINGS=hash` until issue 77 is fixed, and `OPSDESK_MODEL_PROVIDER=scripted`.
