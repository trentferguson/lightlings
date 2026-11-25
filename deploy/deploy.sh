#!/bin/sh
# Deploys an image tag: pull, restart, wait for the health check, and roll back to the
# previous tag if it never turns healthy. Run as root:
#   sudo /opt/lightlings/deploy.sh             # the tag deployed last (or latest)
#   sudo /opt/lightlings/deploy.sh latest
#   sudo /opt/lightlings/deploy.sh <commit sha>   # CI pushes one image per commit
# GitHub's deploy key can only run this script (README.md, "Deploys from GitHub").
set -eu
cd /opt/lightlings

current=$(cat image-tag 2>/dev/null || echo latest)
tag=${1:-$current}
if ! printf '%s' "$tag" | grep -Eqx 'latest|[0-9a-f]{40}'; then
	echo "Not an image tag: expected 'latest' or a full commit SHA" >&2
	exit 2
fi

start() {
	LL_IMAGE_TAG=$1 docker compose pull --quiet app
	LL_IMAGE_TAG=$1 docker compose up -d --build --remove-orphans
}

healthy() {
	# Up to 3 minutes: migrations run before the server starts answering
	for _ in $(seq 36); do
		status=$(docker inspect --format '{{.State.Health.Status}}' \
			"$(docker compose ps -q app)" 2>/dev/null || echo missing)
		[ "$status" = healthy ] && return 0
		sleep 5
	done
	return 1
}

echo "Deploying $tag (was $current)"
start "$tag"
if healthy; then
	echo "$tag" > image-tag
	# Old images go after a week; a rollback past that just pulls again
	docker image prune -af --filter "until=168h" > /dev/null
	echo "Deployed $tag"
	exit 0
fi

echo "$tag never became healthy; last app logs:" >&2
docker compose logs --tail 40 app >&2
if [ "$tag" != "$current" ]; then
	echo "Rolling back to $current" >&2
	start "$current"
	healthy && echo "Back on $current" >&2
fi
exit 1
