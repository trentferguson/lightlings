# Production server

Hosted mode on one Ubuntu 24.04 server (DigitalOcean, `api.lightlings.app`): the API behind
Caddy (automatic HTTPS), with backups to Cloudflare R2. Everything lives in `/opt/lightlings`:

| File | What |
|---|---|
| `docker-compose.yml` | `app` (the `trentferguson/lightlings` image), `caddy`, `litestream` (streams `shared.sqlite` to R2), `backup` (every user file to R2 every 6 hours) |
| `Caddyfile` | HTTPS and the reverse proxy |
| `litestream.yml` | `shared.sqlite` replication, 30 days kept |
| `backup/` | the snapshot job (`rclone` + `sqlite3`), built on the server |
| `.env` | settings and secrets (from `.env.example`; root only, chmod 600) |
| `deploy.sh` | pull an image tag, restart, wait for health, roll back if it fails |
| `setup.sh` | one-time server setup |
| `data/` | `shared.sqlite` + `users/<id>.sqlite`, owned by uid 1000 (the app's user) |
| `image-tag` | the tag deployed last (written by `deploy.sh`) |

R2 layout: `litestream/shared.sqlite/...` (Litestream's own format) and
`snapshots/users/<id>/<time>.sqlite.gz`. A bucket lifecycle rule deletes `snapshots/` after
30 days; unchanged user files are skipped, but re-copied weekly so none ages out.

## First-time setup

1. **Copy this folder** to the server, from the repo root in Git Bash:
   ```bash
   ssh root@api.lightlings.app mkdir -p /opt/lightlings
   scp -r deploy/* deploy/.env.example root@api.lightlings.app:/opt/lightlings/
   ```
2. **Run the setup** on the server:
   ```bash
   ssh root@api.lightlings.app
   cd /opt/lightlings && bash setup.sh
   ```
   It asks for a sudo password for `ops` (save it in 1Password). When it finishes, **keep
   that window open** and check `ssh ops@api.lightlings.app` works in a new one: root login
   is off from now on.
3. **Fill in `.env`** as `ops`:
   ```bash
   cd /opt/lightlings
   sudo cp .env.example .env && sudo chmod 600 .env
   # LL_TOKEN_KEY: generate one, save it in 1Password, paste it into .env
   sudo docker run --rm python:3.12-slim sh -c "pip -q install cryptography && python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'"
   sudo nano .env
   ```
4. **Docker Hub login** (the image is private): make a **read-only** access token on
   Docker Hub (Account settings -> Personal access tokens), then
   `sudo docker login -u trentferguson` and paste it as the password.
5. **Deploy**: `sudo ./deploy.sh latest`, or a full commit SHA (CI pushes an image for
   every commit to `main` and `develop`).
6. **Check**: `curl https://api.lightlings.app/api/health` should say `"ok":true` and
   `"mode":"hosted"`. Backups: `sudo docker compose logs litestream backup`.
7. In the DigitalOcean dashboard: take a **Snapshot** of the clean server, add a **Cloud
   Firewall** (inbound 22, 80, 443 TCP and 443 UDP), and turn on **alerts** for CPU, memory
   and disk.

## Day to day

```bash
cd /opt/lightlings
sudo ./deploy.sh                    # redeploy the current tag
sudo ./deploy.sh <commit sha>       # deploy or roll back to a specific build
sudo docker compose ps              # what's running and healthy
sudo docker compose logs -f app     # app logs ([user] = first 8 characters of the id)
sudo docker compose logs backup     # one line per snapshot run
```

Changed a file in this folder? Root login is off after setup, so copy it through `/tmp` as
`ops` (from the repo root):
```bash
scp deploy/docker-compose.yml ops@api.lightlings.app:/tmp/
```
then on the server:
```bash
sudo install -o root -g root -m 644 /tmp/docker-compose.yml /opt/lightlings/ && rm /tmp/docker-compose.yml
sudo docker compose up -d           # add --build if backup/ changed
```
Scripts (`deploy.sh`, `setup.sh`, `restore-drill.sh`) need `-m 755` instead, and must stay
owned by root.

## Deploys from GitHub

`.github/workflows/deploy.yml` SSHes in as `deploy`, whose key can only run `deploy.sh`.
One-time setup:

1. Make a key pair just for GitHub (no passphrase), e.g. in a temp folder:
   `ssh-keygen -t ed25519 -N "" -C github-deploy -f deploy_key`
2. Copy `deploy_key.pub` to `/opt/lightlings/` on the server and run `sudo bash setup.sh`
   again - it installs the key, restricted to `deploy.sh`.
3. In the GitHub repo: secret `DEPLOY_SSH_KEY` = the private key file
   (`gh secret set DEPLOY_SSH_KEY < deploy_key`), variable `DEPLOY_HOST` =
   `api.lightlings.app`, variable `DEPLOY_KNOWN_HOSTS` = the output of
   `ssh-keyscan api.lightlings.app`. Then delete both key files.
4. Deploy from Actions -> Deploy -> Run workflow. To deploy every `main` build
   automatically, set the repo variable `AUTO_DEPLOY` to `true`.

## Restoring

**Drill** (touches nothing live): `sudo sh restore-drill.sh` restores `shared.sqlite` and a
user's newest snapshot into scratch files and compares them with the live ones. Worth
rerunning after any change to the backups.

For real: stop what writes first: `sudo docker compose stop app litestream backup`.

- **`shared.sqlite`** (users, sessions), from Litestream:
  ```bash
  sudo docker compose run --rm litestream restore -o /data/shared.restored.sqlite /data/shared.sqlite
  ```
  Check it, then move it over `data/shared.sqlite` (delete the old `-wal` and `-shm`).
- **A user's file**, from the snapshots:
  ```bash
  sudo docker compose run --rm --entrypoint rclone backup lsf r2:lightlings-backups/snapshots/users/<id>/
  sudo docker compose run --rm --entrypoint rclone backup copyto r2:lightlings-backups/snapshots/users/<id>/<file> /data/restore.sqlite.gz
  ```
  Then `gunzip` it and move it over `data/users/<id>.sqlite` (delete its `-wal` and `-shm`),
  owned by 1000.

`sudo docker compose up -d` when done. A restore drill on a copy belongs before testers
arrive.
