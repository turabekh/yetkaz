#!/bin/sh
set -u
umask 077

BACKUP_DIR="${BACKUP_DIR:-/backups}"
FILES_DIR="${FILES_DIR:-/data}"
BACKUP_KEEP_DAYS="${BACKUP_KEEP_DAYS:-14}"
BACKUP_INTERVAL_SECONDS="${BACKUP_INTERVAL_SECONDS:-86400}"

log() {
  echo "backup $(date -u +%Y-%m-%dT%H:%M:%SZ) $*"
}

fail() {
  log "FAILED: $*"
  exit 1
}

case "$BACKUP_KEEP_DAYS" in
  ''|*[!0-9]*) fail "BACKUP_KEEP_DAYS must be a whole number of days" ;;
esac
[ "$BACKUP_KEEP_DAYS" -ge 1 ] || fail "BACKUP_KEEP_DAYS must be at least 1"

run_once() {
  stamp="$(date -u +%Y%m%d-%H%M%S)"
  db_file="$BACKUP_DIR/db-$stamp.dump"
  files_file="$BACKUP_DIR/files-$stamp.tar.gz"

  mkdir -p "$BACKUP_DIR" || fail "cannot create $BACKUP_DIR"

  if ! pg_dump -Fc --no-password -f "$db_file.part"; then
    rm -f "$db_file.part"
    fail "pg_dump did not finish; no database backup written"
  fi
  mv "$db_file.part" "$db_file" || fail "cannot move $db_file into place"

  if ! tar -czf "$files_file.part" -C "$FILES_DIR" .; then
    rm -f "$files_file.part" "$db_file"
    fail "tar of $FILES_DIR did not finish; no files backup written"
  fi
  mv "$files_file.part" "$files_file" || fail "cannot move $files_file into place"

  find "$BACKUP_DIR" -maxdepth 1 -type f \( -name 'db-*.dump' -o -name 'files-*.tar.gz' \) -mtime "+$BACKUP_KEEP_DAYS" -delete \
    || fail "cannot delete old backups"
  find "$BACKUP_DIR" -maxdepth 1 -type f -name '*.part' -mmin +60 -delete || true

  log "ok: $(basename "$db_file") $(du -h "$db_file" | cut -f1), $(basename "$files_file") $(du -h "$files_file" | cut -f1), keeping $BACKUP_KEEP_DAYS days"
}

if [ "${1:-}" = "once" ]; then
  run_once
  exit 0
fi

while true; do
  if ! (run_once); then
    sleep "${BACKUP_RETRY_SECONDS:-300}" &
    wait $!
    exit 1
  fi
  sleep "$BACKUP_INTERVAL_SECONDS" &
  wait $!
done
