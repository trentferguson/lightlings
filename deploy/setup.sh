#!/bin/bash
# One-time setup for a fresh Ubuntu 24.04 server, run as root from /opt/lightlings after
# copying this folder there (README.md). Safe to run again: each step checks first.
#
#   - Docker, a 1 GB swap file, the firewall (SSH, HTTP, HTTPS only)
#   - automatic security updates, rebooting at 09:00 UTC when one needs it
#   - an admin user "ops" (your SSH key, sudo with a password) and a "deploy" user that
#     can only run deploy.sh (for GitHub, once deploy_key.pub is here)
#   - SSH: keys only, no root login - test `ssh ops@...` in a second window before
#     closing this one
#   - folder permissions: .env readable by root only, data/ by the app's uid (1000)
set -euo pipefail

DIR=/opt/lightlings
ADMIN=ops
DEPLOY=deploy

if [ "$(id -u)" -ne 0 ]; then echo "Run as root" >&2; exit 1; fi
if [ "$(pwd)" != "$DIR" ] || [ ! -f docker-compose.yml ]; then
	echo "Run from $DIR, next to docker-compose.yml" >&2; exit 1
fi
step() { printf '\n== %s\n' "$1"; }

step "Packages and security updates"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get upgrade -yq
apt-get install -yq ca-certificates curl ufw unattended-upgrades sqlite3

step "Docker"
if ! command -v docker > /dev/null; then
	install -m 0755 -d /etc/apt/keyrings
	curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
	chmod a+r /etc/apt/keyrings/docker.asc
	. /etc/os-release
	echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $VERSION_CODENAME stable" \
		> /etc/apt/sources.list.d/docker.list
	apt-get update -q
	apt-get install -yq docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi
systemctl enable --now docker

step "Swap (1 GB)"
if ! swapon --show | grep -q /swapfile; then
	fallocate -l 1G /swapfile
	chmod 600 /swapfile
	mkswap /swapfile
	swapon /swapfile
	grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi
echo 'vm.swappiness=10' > /etc/sysctl.d/90-swappiness.conf
sysctl -q -p /etc/sysctl.d/90-swappiness.conf

step "Automatic security updates"
cat > /etc/apt/apt.conf.d/20auto-upgrades <<'EOF'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
APT::Periodic::AutocleanInterval "7";
EOF
# Kernel fixes need a reboot; the containers come back on their own (restart: unless-stopped)
cat > /etc/apt/apt.conf.d/52lightlings-reboot <<'EOF'
Unattended-Upgrade::Automatic-Reboot "true";
Unattended-Upgrade::Automatic-Reboot-Time "09:00";
EOF
systemctl enable --now unattended-upgrades

step "Users"
if ! id "$ADMIN" > /dev/null 2>&1; then
	adduser --disabled-password --gecos "" "$ADMIN"
	usermod -aG sudo "$ADMIN"
	install -d -m 700 -o "$ADMIN" -g "$ADMIN" "/home/$ADMIN/.ssh"
	install -m 600 -o "$ADMIN" -g "$ADMIN" /root/.ssh/authorized_keys "/home/$ADMIN/.ssh/authorized_keys"
	echo "Choose a sudo password for $ADMIN (save it in 1Password):"
	passwd "$ADMIN"
fi
if ! id "$DEPLOY" > /dev/null 2>&1; then
	adduser --disabled-password --gecos "" --shell /bin/sh "$DEPLOY"
	install -d -m 700 -o "$DEPLOY" -g "$DEPLOY" "/home/$DEPLOY/.ssh"
fi
echo "$DEPLOY ALL=(root) NOPASSWD: $DIR/deploy.sh" > /etc/sudoers.d/lightlings-deploy
chmod 440 /etc/sudoers.d/lightlings-deploy
visudo -cq
if [ -f deploy_key.pub ]; then
	# The key can only run deploy.sh, with the tag it sends as the one argument
	printf 'command="sudo %s/deploy.sh \\"$SSH_ORIGINAL_COMMAND\\"",restrict %s\n' \
		"$DIR" "$(cat deploy_key.pub)" > "/home/$DEPLOY/.ssh/authorized_keys"
	chown "$DEPLOY:$DEPLOY" "/home/$DEPLOY/.ssh/authorized_keys"
	chmod 600 "/home/$DEPLOY/.ssh/authorized_keys"
	echo "Deploy key installed"
fi

step "Folder permissions"
chown -R root:root "$DIR"
chmod 755 "$DIR" deploy.sh setup.sh
[ -f .env ] && chmod 600 .env
install -d -m 700 -o 1000 -g 1000 data
chown -R 1000:1000 data

step "Firewall"
ufw default deny incoming
ufw default allow outgoing
ufw allow OpenSSH
ufw allow 80/tcp
ufw allow 443/tcp
ufw allow 443/udp
ufw --force enable

step "SSH: keys only, no root login"
# sshd uses the first value it reads, and 01- sorts before the cloud image's own files
cat > /etc/ssh/sshd_config.d/01-lightlings.conf <<EOF
PermitRootLogin no
PasswordAuthentication no
KbdInteractiveAuthentication no
AllowUsers $ADMIN $DEPLOY
EOF
sshd -t
systemctl reload ssh || systemctl restart ssh

printf '\nDone. Before closing this window, check in a new one: ssh %s@<this server>\n' "$ADMIN"
