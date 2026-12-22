#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
[ "$(id -u)" = 0 ] || { echo "Run as root: sudo guards/install.sh"; exit 1; }
install -m 755 vpn-guard media-guard seerr-requests /usr/local/sbin/
install -m 644 vpn-guard.service vpn-guard.timer media-guard.service media-guard.timer seerr-requests.service seerr-requests.timer /etc/systemd/system/
if [ ! -f /etc/default/media-stack ]; then
  install -m 600 media-stack.conf /etc/default/media-stack
  for v in MEDIA_DIR CONFIG_DIR STATUS_DIR; do
    val=$(sed -n "s/^$v=//p" ../.env 2>/dev/null || true)
    [ -n "$val" ] && sed -i "s#^$v=.*#$v=$val#" /etc/default/media-stack
  done
fi
set -a
. /etc/default/media-stack
set +a
mkdir -p "$STATUS_DIR"
systemctl daemon-reload
echo "Files the media check would quarantine right now:"
/usr/local/sbin/media-guard --dry-run
systemctl enable --now vpn-guard.timer media-guard.timer seerr-requests.timer
echo "Guards installed. Results are in $STATUS_DIR and show up on Homepage."
