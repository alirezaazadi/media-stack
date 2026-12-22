# Remote access with Tailscale

Never forward ports on your router for this stack. [Tailscale](https://tailscale.com) gives you a private, encrypted network between your own devices, so you can watch Jellyfin or request something in Seerr from anywhere, with nothing open to the internet. It is free for personal use and has apps for phones, tablets, Apple TV, Android TV, Windows, macOS and Linux.

```mermaid
flowchart LR
    phone["Phone, laptop or TV<br/>away from home"] -->|"WireGuard (Tailscale)"| host
    family["Family member<br/>own Tailscale login"] -->|"only Jellyfin and Seerr"| host
    subgraph host["Docker host running media-stack + Tailscale"]
        jf["Jellyfin :8096"]
        se["Seerr :5055"]
        hp["Homepage :3000"]
        arr["Sonarr, Radarr, Prowlarr, qBittorrent"]
    end
    host -. "downloads still leave only through" .-> vpn(("VPN provider"))
```

Tailscale and the download VPN do different jobs and do not interfere:

- **Tailscale** carries *your* traffic to the server.
- **gluetun** carries the *apps'* traffic to the internet.

## 1. Put Tailscale on the Docker host

```bash
curl -fsSL https://tailscale.com/install.sh | sh
sudo tailscale up
```

Open the login link it prints, then name the machine, for example `media`, in the [admin console](https://login.tailscale.com/admin/machines). Turn on **MagicDNS** under DNS, so every device can use the name instead of the `100.x.y.z` address.

In a Proxmox LXC, Tailscale needs `/dev/net/tun`. The container already has it for gluetun (see the README).

## 2. Open the apps from anywhere

With Tailscale running on your phone or laptop:

| App | Address |
| --- | --- |
| Jellyfin | `http://media:8096` |
| Seerr | `http://media:5055` |
| Homepage | `http://media:3000` |
| Sonarr, Radarr, Prowlarr, Bazarr, qBittorrent | `http://media:8989`, `:7878`, `:9696`, `:6767`, `:8080` |

**Adding the server to Jellyfin's apps:** use `http://media:8096`. With Tailscale on, the same address works at home and away.

**Apps inside the VPN container:** Sonarr, Radarr, Seerr and the others live in gluetun's network. They still answer over Tailscale, because gluetun accepts connections to its published ports and lets the replies back out; this was tested against a real setup. If they ever stop answering over Tailscale while Jellyfin still works, add the Tailscale range to `LAN_SUBNET` and recreate gluetun:

```text
LAN_SUBNET=192.168.1.0/24,100.64.0.0/10
```

```bash
docker compose up -d gluetun
```

**Remote clients and Jellyfin's bitrate limits:** Jellyfin treats Tailscale clients as remote, so remote bitrate limits apply to them. To have them count as local, add `100.64.0.0/10` to Dashboard, Networking, LAN networks.

## 3. HTTPS (optional)

Tailscale can give the server a real certificate on its `ts.net` name:

1. In the admin console, under DNS, turn on **HTTPS Certificates**.
2. On the host:

   ```bash
   sudo tailscale serve --bg --https=443 http://localhost:8096
   sudo tailscale serve --bg --https=8443 http://localhost:5055
   ```

Jellyfin is then at `https://media.<your-tailnet>.ts.net` and Seerr at `https://media.<your-tailnet>.ts.net:8443`. Only devices in your tailnet can reach them. This is `serve`, not `funnel`, so nothing is published to the internet.

## 4. Share with family

Each person needs their own free Tailscale login. There are two ways to give them access.

### Share the machine (simplest)

In the admin console:

1. Open the machine's menu and choose **Share**.
2. Send the invite link.

They accept it in their own tailnet and can then reach `media` at its `100.x.y.z` address. They see that one machine only, and nothing else of yours.

### Invite them into your tailnet with limited access

Use this when you want them on the same names as you (MagicDNS, HTTPS names).

1. Invite them as **Members** (Users, Invite).
2. Tag the media server, so rules can point at it. Add `"tagOwners": {"tag:media": ["you@example.com"]}` (your login) to the policy, then run `sudo tailscale up --advertise-tags=tag:media` on the host.
3. Replace the default "allow everything" policy with grants. Put your own login where it says `you@example.com`, so you keep full access; members get only Jellyfin and Seerr:

```json
{
  "tagOwners": {"tag:media": ["you@example.com"]},
  "grants": [
    {"src": ["you@example.com"], "dst": ["*"], "ip": ["*"]},
    {"src": ["autogroup:member"], "dst": ["tag:media"], "ip": ["tcp:8096", "tcp:5055", "tcp:443", "tcp:8443"]}
  ]
}
```

4. Under Users, turn on **Require approval for new users**, so an invite link cannot be reused by someone else.

Then they:

1. install Tailscale and log in with their invite
2. open the Jellyfin app with `http://media:8096`
3. request things in Seerr at `http://media:5055`

Create a Jellyfin user and a Seerr login for each of them. Do not give members access to qBittorrent, Sonarr, Radarr or Prowlarr.

## 5. Bigger setups: one HTTPS name for everything

If you already run a reverse proxy and your own DNS on a small always-on device (for example Caddy and AdGuard Home on a Raspberry Pi), a different setup gives every app a real `https://jellyfin.home.example.com` name. It looks the same at home and away:

- **The proxy device:** a wildcard certificate for `*.home.example.com`, issued with a DNS challenge.
- **Your DNS:** points `*.home.example.com` at that device.
- **Tailscale on the proxy device:** it advertises a subnet route to **its own address only** (`--advertise-routes=<device-ip>/32`). Approve the route in the admin console.
- **Split DNS:** in the admin console, send `home.example.com` to the proxy device's Tailscale address.
- **Grants:** members get `tcp:443` on the proxy and DNS on the device, nothing else.
