#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -f .env ]; then
  cp .env.example .env
  chmod 600 .env
  echo "Created .env. Fill in your VPN details and paths, then run sudo ./setup.sh again."
  exit 0
fi
[ "$(id -u)" = 0 ] || { echo "Run as root: sudo ./setup.sh"; exit 1; }
set -a
. ./.env
set +a
for v in VPN_SERVICE_PROVIDER WIREGUARD_PRIVATE_KEY WIREGUARD_ADDRESSES SERVER_COUNTRIES CONFIG_DIR MEDIA_DIR LAN_SUBNET; do
  [ -n "${!v:-}" ] || { echo "Set $v in .env first."; exit 1; }
done
[ -c /dev/net/tun ] || { echo "/dev/net/tun is missing. On a Proxmox LXC, pass it through first (see README)."; exit 1; }
command -v docker >/dev/null || { echo "Docker is not installed (https://docs.docker.com/engine/install/)."; exit 1; }
command -v python3 >/dev/null || { echo "python3 is required."; exit 1; }

set_env() { sed -i "s#^$1=.*#$1=$2#" .env; export "$1=$2"; }
[ -n "${HOST_IP:-}" ] || set_env HOST_IP "$(hostname -I | awk '{print $1}')"
[ -n "${HOMEPAGE_ALLOWED_HOSTS:-}" ] || set_env HOMEPAGE_ALLOWED_HOSTS "$HOST_IP:3000"
[ -n "${QBIT_PASSWORD:-}" ] || set_env QBIT_PASSWORD "$(python3 -c 'import secrets, string; print("".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(20)))')"

mkdir -p "$CONFIG_DIR"/{qbittorrent/qBittorrent,prowlarr,sonarr,radarr,bazarr,seerr,jellyfin} "${STATUS_DIR:-/var/lib/media-stack}"
for d in "$MEDIA_DIR" "$MEDIA_DIR"/downloads "$MEDIA_DIR"/downloads/{incomplete,tv,movies} "$MEDIA_DIR"/{tv,movies}; do
  mkdir -p "$d"
  chown "$PUID:$PGID" "$d"
done

conf="$CONFIG_DIR/qbittorrent/qBittorrent/qBittorrent.conf"
if [ ! -f "$conf" ]; then
  hash=$(python3 -c 'import base64, hashlib, os; s = os.urandom(16); h = hashlib.pbkdf2_hmac("sha512", os.environ["QBIT_PASSWORD"].encode(), s, 100000); print(base64.b64encode(s).decode() + ":" + base64.b64encode(h).decode())')
  printf '[LegalNotice]\nAccepted=true\n\n[Preferences]\nWebUI\\LocalHostAuth=false\nWebUI\\Password_PBKDF2="@ByteArray(%s)"\nWebUI\\Username=%s\n' "$hash" "$QBIT_USERNAME" > "$conf"
  echo "qBittorrent login: $QBIT_USERNAME, password in .env (QBIT_PASSWORD)."
fi
[ -d "$CONFIG_DIR/homepage" ] || cp -R homepage "$CONFIG_DIR/homepage"
chown -R "$PUID:$PGID" "$CONFIG_DIR"

if [ -e /dev/dri/renderD128 ]; then
  set_env RENDER_GID "$(stat -c %g /dev/dri/renderD128)"
  set_env COMPOSE_FILE compose.yml:compose.gpu.yml
  echo "GPU found: Jellyfin will use /dev/dri for hardware transcoding."
fi

echo "Ready. Next: docker compose up -d, then sudo ./configure.py"
