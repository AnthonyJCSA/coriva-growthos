#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [ ! -f .env ]; then cp .env.example .env; fi
python3 - <<'PY'
from pathlib import Path
import secrets
p=Path('.env');s=p.read_text()
s=s.replace('APP_API_KEY=CHANGE_ME_GENERATE_WITH_SETUP_SCRIPT','APP_API_KEY='+secrets.token_urlsafe(42))
s=s.replace('POSTGRES_PASSWORD=CHANGE_ME_GENERATE_WITH_SETUP_SCRIPT','POSTGRES_PASSWORD='+secrets.token_urlsafe(32))
p.write_text(s)
PY
mkdir -p secrets
printf 'Listo. Ejecuta: docker compose up -d --build. Web: http://localhost:3078\n'
