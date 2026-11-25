#!/bin/sh
# Restore drill: pulls shared.sqlite (Litestream) and one user's newest snapshot from R2
# into scratch files, checks they open and match the live data, then deletes them.
# Touches nothing live. Run as root: sudo sh restore-drill.sh [user id]
set -eu
cd /opt/lightlings

id=${1:-$(ls data/users | grep -Ex '[0-9a-f]{32}\.sqlite' | head -1 | cut -d. -f1)}
[ -n "$id" ] || { echo "No user files yet" >&2; exit 1; }
# Live files are read as the app's uid: a WAL file root creates could lock the app out
live() { setpriv --reuid=1000 --regid=1000 --clear-groups sqlite3 "$@"; }
clean() { rm -f data/drill-shared.sqlite* data/drill-user.sqlite*; }
clean
trap clean EXIT

echo "== shared.sqlite from Litestream"
docker compose run --rm -T --no-deps litestream restore -o /data/drill-shared.sqlite /data/shared.sqlite
echo "integrity: $(sqlite3 data/drill-shared.sqlite 'PRAGMA integrity_check')"
echo "users: backup $(sqlite3 data/drill-shared.sqlite 'SELECT count(*) FROM users'), live $(live data/shared.sqlite 'SELECT count(*) FROM users')"

echo "== user ${id%"${id#????????}"} from the newest snapshot"
rclone() { docker compose run --rm -T --no-deps --entrypoint rclone backup "$@"; }
latest=$(rclone lsf "r2:lightlings-backups/snapshots/users/$id/" | sort | tail -1)
[ -n "$latest" ] || { echo "No snapshots for this user" >&2; exit 1; }
echo "snapshot: $latest"
rclone copyto "r2:lightlings-backups/snapshots/users/$id/$latest" /data/drill-user.sqlite.gz
gunzip -f data/drill-user.sqlite.gz
echo "integrity: $(sqlite3 data/drill-user.sqlite 'PRAGMA integrity_check')"
for table in completions activity_runs manual_checks expeditions; do
	echo "$table: backup $(sqlite3 data/drill-user.sqlite "SELECT count(*) FROM $table"), live $(live "data/users/$id.sqlite" "SELECT count(*) FROM $table")"
done
echo "== Drill passed if both say ok and the counts match (live may be ahead by what changed since)"
