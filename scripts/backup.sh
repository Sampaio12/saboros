#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
: "\${DATABASE_URL:?DATABASE_URL não definida}"
: "\${BACKUP_GPG_RECIPIENT:?BACKUP_GPG_RECIPIENT não definida}"
: "\${BACKUP_S3_URI:?BACKUP_S3_URI não definida}"
for cmd in pg_dump gpg aws; do command -v "$cmd" >/dev/null || { echo "$cmd não encontrado" >&2; exit 1; }; done
backup_dir="\${BACKUP_DIR:-./backups}"; retention_days="\${BACKUP_RETENTION_DAYS:-30}"
mkdir -p "$backup_dir"; chmod 700 "$backup_dir"
stamp="$(date -u +%Y%m%dT%H%M%SZ)"; plain="$backup_dir/saboros-$stamp.dump"; encrypted="$plain.gpg"
trap 'rm -f "$plain" "$encrypted"' EXIT
pg_dump --dbname="$DATABASE_URL" --format=custom --no-owner --no-acl --file="$plain"
gpg --batch --yes --trust-model always --recipient "$BACKUP_GPG_RECIPIENT" --encrypt --output "$encrypted" "$plain"
test -s "$encrypted"
aws s3 cp "$encrypted" "$BACKUP_S3_URI/$(basename "$encrypted")" --only-show-errors
find "$backup_dir" -type f -name 'saboros-*.gpg' -mtime "+$retention_days" -delete
echo "Backup cifrado enviado ao storage externo."
