#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

: "\${BACKUP_FILE:?Informe BACKUP_FILE (.dump.gpg)}"
: "\${RESTORE_ADMIN_URL:?Informe RESTORE_ADMIN_URL para criar o banco temporário}"
: "\${SOURCE_DATABASE_URL:?Informe SOURCE_DATABASE_URL; pare gravações para comparar o snapshot}"

checksum_file="\${BACKUP_SHA256_FILE:-$BACKUP_FILE.sha256}"
: "\${checksum_file:?Arquivo SHA-256 não definido}"

for cmd in gpg createdb dropdb pg_restore psql sha256sum python3; do
  command -v "$cmd" >/dev/null || { echo "Comando obrigatório não encontrado: $cmd" >&2; exit 1; }
done
test -s "$BACKUP_FILE" || { echo "Backup não encontrado/vazio: $BACKUP_FILE" >&2; exit 1; }
test -s "$checksum_file" || { echo "Checksum não encontrado/vazio: $checksum_file" >&2; exit 1; }

tmp="$(mktemp -d)"
db="saboros_restore_test_$(date -u +%s)_$$"
cleanup() {
  dropdb --if-exists --maintenance-db="$RESTORE_ADMIN_URL" "$db" >/dev/null 2>&1 || true
  rm -rf "$tmp"
}
trap cleanup EXIT

gpg --batch --decrypt --output "$tmp/restore.dump" "$BACKUP_FILE"
expected="$(tr -d '[:space:]' < "$checksum_file")"
[[ "$expected" =~ ^[a-fA-F0-9]{64}$ ]] || { echo "Arquivo SHA-256 inválido." >&2; exit 1; }
actual="$(sha256sum "$tmp/restore.dump" | awk '{print $1}')"
[[ "$actual" == "$expected" ]] || { echo "Checksum SHA-256 divergente; restauração abortada." >&2; exit 1; }

createdb --maintenance-db="$RESTORE_ADMIN_URL" "$db"
restore_url="$(python3 - "$RESTORE_ADMIN_URL" "$db" <<'PY'
import sys
from urllib.parse import urlsplit, urlunsplit
u = urlsplit(sys.argv[1])
print(urlunsplit((u.scheme, u.netloc, "/" + sys.argv[2], u.query, u.fragment)))
PY
)"
pg_restore --dbname="$restore_url" --no-owner --no-acl --exit-on-error "$tmp/restore.dump"

# Fingerprint determinístico de cada tabela pública: contagem + SHA-256 dos
# registros JSON ordenados. SOURCE_DATABASE_URL deve apontar para o banco
# original sem novas escritas desde o backup.
fingerprint() {
  local url="$1"
  local table count digest
  while IFS= read -r table; do
    [[ "$table" =~ ^[A-Za-z0-9_]+$ ]] || { echo "Nome de tabela inesperado: $table" >&2; return 1; }
    count="$(psql "$url" -X -qAt -v ON_ERROR_STOP=1 -c "SELECT count(*) FROM public.\"$table\"")"
    digest="$(psql "$url" -X -qAt -v ON_ERROR_STOP=1 \
      -c "COPY (SELECT to_jsonb(t)::text FROM public.\"$table\" AS t ORDER BY 1) TO STDOUT" \
      | sha256sum | awk '{print $1}')"
    printf '%s|%s|%s\n' "$table" "$count" "$digest"
  done < <(psql "$url" -X -qAt -v ON_ERROR_STOP=1 \
    -c "SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename")
}

fingerprint "$SOURCE_DATABASE_URL" > "$tmp/origem.manifest"
fingerprint "$restore_url" > "$tmp/restaurado.manifest"
if ! diff -u "$tmp/origem.manifest" "$tmp/restaurado.manifest"; then
  echo "Falha: contagens/checksums por tabela divergem." >&2
  exit 1
fi

echo "Checksum do dump válido."
echo "Contagens e checksums de todas as tabelas públicas conferem com a origem."
