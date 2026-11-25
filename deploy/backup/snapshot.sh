#!/bin/sh
# Copies every user's database to R2 every LL_SNAPSHOT_HOURS hours, as
# snapshots/users/<id>/<UTC time>.sqlite.gz. The bucket's lifecycle rule deletes
# snapshots after 30 days, so each copy is a new object and nothing is overwritten.
set -u

DATA=/data
STATE=$DATA/.snapshots
HOURS=${LL_SNAPSHOT_HOURS:-6}
# Unchanged files are skipped, but re-copied after this long so an idle user's last
# snapshot never ages out of the bucket
REFRESH_MINUTES=$((7 * 24 * 60))

mkdir -p "$STATE"

snapshot_user() {
	db=$1
	id=$(basename "$db" .sqlite)
	stamp=$STATE/$id.stamp
	if [ -f "$stamp" ] && [ ! "$db" -nt "$stamp" ] && [ ! "$db-wal" -nt "$stamp" ] \
		&& [ -z "$(find "$stamp" -mmin +$REFRESH_MINUTES)" ]; then
		return 2
	fi
	tmp=$STATE/$id.tmp.sqlite
	rm -f "$tmp" "$tmp.gz"
	# SQLite's online backup: a consistent copy while the app keeps writing
	if ! sqlite3 "$db" ".backup '$tmp'" \
		|| [ "$(sqlite3 "$tmp" 'PRAGMA quick_check')" != "ok" ]; then
		rm -f "$tmp"
		return 1
	fi
	gzip -9 "$tmp"
	if rclone copyto --quiet "$tmp.gz" \
		"r2:$LL_R2_BUCKET/snapshots/users/$id/$(date -u +%Y-%m-%dT%H%M%SZ).sqlite.gz"; then
		touch "$stamp"
		rm -f "$tmp.gz"
		return 0
	fi
	rm -f "$tmp.gz"
	return 1
}

run_once() {
	copied=0 skipped=0 failed=0
	for db in "$DATA"/users/*.sqlite; do
		[ -f "$db" ] || continue
		# The app's pre-migration copies (<id>.pre-NNNN.sqlite) aren't users
		case $(basename "$db") in *.*.sqlite) continue ;; esac
		snapshot_user "$db"
		case $? in
			0) copied=$((copied + 1)) ;;
			2) skipped=$((skipped + 1)) ;;
			*) failed=$((failed + 1)); echo "snapshot failed for $(basename "$db" .sqlite | cut -c1-8)" ;;
		esac
	done
	# Stamps of deleted users
	for stamp in "$STATE"/*.stamp; do
		[ -f "$stamp" ] || continue
		[ -f "$DATA/users/$(basename "$stamp" .stamp).sqlite" ] || rm -f "$stamp"
	done
	echo "snapshots: $copied copied, $skipped unchanged, $failed failed"
	[ "$failed" -eq 0 ] && touch "$STATE/last_ok"
}

while true; do
	run_once
	sleep $((HOURS * 3600))
done
