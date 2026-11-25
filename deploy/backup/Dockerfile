FROM rclone/rclone:1.68.2
RUN apk add --no-cache sqlite
COPY snapshot.sh /usr/local/bin/snapshot.sh
ENTRYPOINT ["/bin/sh", "/usr/local/bin/snapshot.sh"]
