# PostgreSQL backup and restore

A database archive contains the filing catalog, normalized sections, XBRL
facts, chunk text and vectors, and the Alembic revision. Use the PostgreSQL 16
client tools supplied by the pgvector Compose image. Keep SEC response caches
and local settings separately if the recovery also needs to resume ingestion.

## Create an archive

From the repository root with the database service running:

```sh
backup_dir=$(mktemp -d "${TMPDIR:-/tmp}/filinglens-backup.XXXXXX")
archive="$backup_dir/filinglens.dump"

docker compose exec -T db sh -eu -c \
  'pg_dump --format=custom --no-owner --no-privileges -U "$POSTGRES_USER" "$POSTGRES_DB"' \
  > "$archive"
docker compose exec -T db pg_restore --list < "$archive" > "$backup_dir/contents.txt"
(cd "$backup_dir" && shasum -a 256 filinglens.dump > filinglens.dump.sha256)
```

Keep the dump, listing and checksum together. Take the archive between
backfill runs when you want to compare table counts to the live database.
A successful `pg_dump` captures a consistent snapshot of concurrent writes.

## Verify the archive in a fresh database

Use a distinct database in the pgvector cluster. The restore command stops
on the first error and executes the restore in one transaction.

```sh
(cd "$backup_dir" && shasum -a 256 -c filinglens.dump.sha256)
restore_db="filinglens_restore_$(date -u +%Y%m%d%H%M%S)_$$"

docker compose exec -T db sh -eu -c \
  'createdb -U "$POSTGRES_USER" "$1"' sh "$restore_db"
docker compose exec -T db sh -eu -c \
  'pg_restore --exit-on-error --single-transaction --no-owner --no-privileges -U "$POSTGRES_USER" -d "$1"' \
  sh "$restore_db" < "$archive"
```

Compare the live and restored archive using the same query.

```sh
cat > "$backup_dir/counts.sql" <<'SQL'
SELECT version_num FROM alembic_version;
SELECT extversion FROM pg_extension WHERE extname = 'vector';
SELECT 'filings', count(*) FROM filings
UNION ALL SELECT 'filing_amendments', count(*) FROM filing_amendments
UNION ALL SELECT 'facts', count(*) FROM facts
UNION ALL SELECT 'sections', count(*) FROM sections
UNION ALL SELECT 'chunks', count(*) FROM chunks
ORDER BY 1;
SQL

docker compose exec -T db sh -eu -c \
  'psql -X -v ON_ERROR_STOP=1 -At -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
  < "$backup_dir/counts.sql" > "$backup_dir/source.txt"
docker compose exec -T db sh -eu -c \
  'psql -X -v ON_ERROR_STOP=1 -At -U "$POSTGRES_USER" -d "$1"' sh "$restore_db" \
  < "$backup_dir/counts.sql" > "$backup_dir/restored.txt"
diff -u "$backup_dir/source.txt" "$backup_dir/restored.txt"
```

Point a separate API process at the restored database through `DATABASE_URL`
and check `/health`, a known filing section and a known `/calculate` result.
For recovery, switch the application database URL to the verified database
and restart. Reapply grants for the application role if the dump was restored
into a different cluster.

After a drill, remove the temporary database you created. Keep the archive
according to the project's retention requirements.

```sh
docker compose exec -T db sh -eu -c \
  'case "$1" in filinglens_restore_*) dropdb -U "$POSTGRES_USER" "$1";; *) exit 1;; esac' \
  sh "$restore_db"
```
