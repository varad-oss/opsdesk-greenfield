#!/bin/bash
# Prepares a fresh Ubuntu 24.04 server once: Docker, a swap file, and /opt/opsdesk/.env with new secrets.
# Usage: sudo bash setup.sh <site address, e.g. opsdesk-tbo.duckdns.org or 203.0.113.7.sslip.io>
set -euo pipefail
SITE="${1:?site address}"
apt-get update -q
apt-get install -yq docker.io docker-compose-v2
systemctl enable --now docker
if [ ! -f /swapfile ]; then
  fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
  echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi
mkdir -p /opt/opsdesk
if [ ! -f /opt/opsdesk/.env ]; then
  secret() { openssl rand -hex 32; }
  cat > /opt/opsdesk/.env <<ENV
SITE_ADDRESS=$SITE
DB_OWNER_PASSWORD=$(secret)
APP_DB_PASSWORD=$(secret)
OPSDESK_ENV=staging
OPSDESK_JWT_SECRET=$(secret)
OPSDESK_CORS_ORIGINS=https://$SITE
OPSDESK_MODEL_PROVIDER=scripted
OPSDESK_EMBEDDINGS=fastembed
# On the files volume, so the model is downloaded once and not after every restart.
FASTEMBED_CACHE_PATH=/app/backend/var/fastembed
OPSDESK_BACKGROUND_LOOPS=true
OPSDESK_FILE_STORE_DIR=./var/files
ENV
  chmod 600 /opt/opsdesk/.env
fi
echo "Ready. Deploy with infra/staging/deploy.sh."
