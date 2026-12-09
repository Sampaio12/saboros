#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

: "\${DATABASE_URL:?DATABASE_URL não definida}"
: "\${BACKUP_GPG_RECIPIENT:?BACKUP_GPG_RECIPIENT não definida}"
: "\${BACKUP_S3_URI:?BACKUP_S3_URI não definida}"

for cmd in pg_dump gpg aws sha256sum; do
  command -v "$cmd" >/dev/null || { echo "Comando obrigatório não encontrado: $cmd" >&2; exit 1; }
done

backup_dir="\${BACKUP_DIR:-./backups}"
retention_days="\${BACKUP_RETENTION_DAYS:-30}"
mkdir -p "$backup_dir"
chmod 700 "$backup_dir"

stamp="$(date -u +%Y%m%dT%H%M%SZ)"
plain="$backup_dir/saboros-$stamp.dump"
encrypted="$plain.gpg"
checksum="$encrypted.sha256"
trap 'rm -f "$plain" "$encrypted"' EXIT

# pg_dump usa snapshot consistente próprio; checksum é calculado sobre o dump
# custom descompactado (antes da cifra OpenPGP).
pg_dump --dbname="$DATABASE_URL" --format=custom --no-owner --no-acl --file="$plain"
test -s "$plain"
sha256sum "$plain" | awk '{print $1}' > "$checksum"

gpg --batch --yes --recipient "$BACKUP_GPG_RECIPIENT" --encrypt \
  --output "$encrypted" "$plain"
test -s "$encrypted"
test -s "$checksum"

aws s3 cp "$encrypted" "$BACKUP_S3_URI/$(basename "$encrypted")" --only-show-errors
aws s3 cp "$checksum" "$BACKUP_S3_URI/$(basename "$checksum")" --only-show-errors

find "$backup_dir" -type f \( -name 'saboros-*.dump.gpg' -o -name 'saboros-*.dump.gpg.sha256' \) \
  -mtime "+$retention_days" -delete

echo "Backup cifrado e checksum enviados ao storage externo:"
echo "  $(basename "$encrypted")"
echo "  $(basename "$checksum")"
