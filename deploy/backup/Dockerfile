FROM rclone/rclone:1.68.2
RUN apk add --no-cache sqlite
COPY snapshot.sh /usr/local/bin/snapshot.sh
# nosemgrep: dockerfile.security.missing-user-entrypoint.missing-user-entrypoint - docker-compose.yml runs this as 1000:1000
ENTRYPOINT ["/bin/sh", "/usr/local/bin/snapshot.sh"]
