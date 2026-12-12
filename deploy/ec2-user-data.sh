#!/usr/bin/env bash
# Amazon Linux 2023 user-data bootstrap for a single-host Docker Compose deployment.
#
# Before launching the instance, replace REPO_URL (or pre-stage the project at
# /opt/sanad) and set the secrets/public URL in the exported variables below.
# This script must run as root, which cloud-init does.
set -euxo pipefail

APP_DIR="/opt/sanad"
REPO_URL="${REPO_URL:-}"
PUBLIC_BASE_URL="${PUBLIC_BASE_URL:-}"
COMPOSE_VERSION="${COMPOSE_VERSION:-v2.39.1}"
POSTGRES_PASSWORD="${POSTGRES_PASSWORD:-$(openssl rand -hex 16)}"
LLM_API_KEY="${LLM_API_KEY:-}"
LLM_PROVIDER="${LLM_PROVIDER:-deepseek}"
LLM_BASE_URL="${LLM_BASE_URL:-https://api.deepseek.com/v1}"
LLM_MODEL="${LLM_MODEL:-deepseek-chat}"

dnf update -y
dnf install -y docker git nginx
systemctl enable --now docker
systemctl enable --now nginx
usermod -aG docker ec2-user || true

if ! docker compose version >/dev/null 2>&1; then
  mkdir -p /usr/local/lib/docker/cli-plugins
  curl -fsSL "https://github.com/docker/compose/releases/download/${COMPOSE_VERSION}/docker-compose-linux-x86_64" \
    -o /usr/local/lib/docker/cli-plugins/docker-compose
  chmod +x /usr/local/lib/docker/cli-plugins/docker-compose
fi

mkdir -p "${APP_DIR}"
if [ -n "${REPO_URL}" ]; then
  if [ ! -d "${APP_DIR}/.git" ]; then
    git clone "${REPO_URL}" "${APP_DIR}"
  else
    git -C "${APP_DIR}" pull --ff-only
  fi
fi

if [ ! -f "${APP_DIR}/docker-compose.yml" ]; then
  echo "Project sources missing in ${APP_DIR}. Set REPO_URL or pre-stage the repository." >&2
  exit 1
fi

cd "${APP_DIR}"

cat > .env <<EOF
APP_ENV=production
POSTGRES_DB=sanad
POSTGRES_USER=sanad
POSTGRES_PASSWORD=${POSTGRES_PASSWORD}
CORS_ORIGINS=${PUBLIC_BASE_URL:-http://localhost}
NEXT_PUBLIC_API_BASE_URL=
LLM_PROVIDER=${LLM_PROVIDER}
LLM_BASE_URL=${LLM_BASE_URL}
LLM_MODEL=${LLM_MODEL}
LLM_API_KEY=${LLM_API_KEY}
EMBEDDING_PROVIDER=auto
RERANKER_PROVIDER=auto
OCR_ENABLED=true
OCR_ENGINE=tesseract
EOF

install -m 0644 deploy/nginx.conf /etc/nginx/conf.d/sanad.conf
nginx -t
systemctl reload nginx

docker compose up -d --build
docker compose ps

echo "Sanad is building. Check: curl -fsS http://127.0.0.1/health"
