#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
: "\${BACKUP_FILE:?Informe BACKUP_FILE (.dump.gpg)}"
: "\${RESTORE_ADMIN_URL:?Informe RESTORE_ADMIN_URL para instância temporária}"
for cmd in gpg createdb dropdb pg_restore psql; do command -v "$cmd" >/dev/null || exit 1; done
tmp="$(mktemp -d)"; db="saboros_restore_test_$(date -u +%s)_$$"
trap 'dropdb --if-exists --maintenance-db="$RESTORE_ADMIN_URL" "$db" >/dev/null 2>&1 || true; rm -rf "$tmp"' EXIT
gpg --batch --decrypt --output "$tmp/restore.dump" "$BACKUP_FILE"
createdb --maintenance-db="$RESTORE_ADMIN_URL" "$db"
restore_url="$(python3 - "$RESTORE_ADMIN_URL" "$db" <<'PY'
import sys
from urllib.parse import urlsplit,urlunsplit
u=urlsplit(sys.argv[1]); print(urlunsplit((u.scheme,u.netloc,"/"+sys.argv[2],u.query,u.fragment)))
PY
)"
pg_restore --dbname="$restore_url" --no-owner --no-acl --exit-on-error "$tmp/restore.dump"
psql "$restore_url" -v ON_ERROR_STOP=1 -Atc "SELECT schemaname||'.'||tablename||'='||n_live_tup FROM pg_stat_user_tables ORDER BY 1"
echo "Restauração concluída; compare as contagens com o manifesto esperado."
