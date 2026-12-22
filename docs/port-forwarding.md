# Port forwarding for seeding

Port forwarding is optional. The stack downloads and seeds without it; with it, qBittorrent reaches more peers and uploads much more. This page explains what it does, which VPN providers offer it, and how to turn it on.

**Never forward a port on your home router for this stack.** All torrent traffic goes through the VPN, and the kill switch blocks everything else. The port forwarding meant here is a service of your VPN provider.

## What it does

BitTorrent peers find each other through trackers and DHT, and then one side opens a connection to the other. Once a connection is open, data flows both ways.

- **Connectable peer:** other peers can open connections to it, because a port is open for incoming connections.
- **Not connectable ("firewalled"):** it can only open connections itself. Incoming connections are dropped.

Behind a VPN, incoming connections arrive at the VPN server, which drops them. With port forwarding, the provider opens one port on its server for you and passes every incoming connection on it through the tunnel to qBittorrent.

```mermaid
flowchart LR
    peer["Another peer"] -->|"incoming connection<br/>to VPN server : port"| vpn["VPN server"]
    vpn -->|"forwarded port:<br/>through the tunnel"| qb["qBittorrent"]
    vpn -. "no forwarded port" .-> drop(("dropped"))
```

## What happens without it

- **You still download and upload.** qBittorrent connects out to other peers, and data flows both ways on those connections.
- **But only with connectable peers.** Two firewalled peers usually can't reach each other. Hole punching over uTP ([BEP 55](http://bittorrent.org/beps/bep_0055.html)) can sometimes connect them through a third peer, but you can't count on it.
- **What you notice:**
  - Popular public torrents: little difference, since there are plenty of connectable peers.
  - Rare or old torrents: fewer peers, slower or stuck downloads.
  - Seeding: much less upload, because most of your upload comes from peers connecting to you. Building ratio on private trackers is hard, and some private trackers mark you "not connectable".
- **In qBittorrent:** the connection icon in the status bar shows a firewall warning instead of a green globe.

## Providers

| Provider | Port forwarding | In this stack |
| --- | --- | --- |
| Proton VPN | Yes, on all paid plans, on P2P servers only. It uses NAT-PMP; the port is random and usually changes when you reconnect. | Automatic: gluetun gets the port and sets it in qBittorrent |
| Private Internet Access, Perfect Privacy, PrivateVPN | Yes | Automatic in gluetun |
| AirVPN | Yes, a fixed port you reserve on their website | By hand, see [AirVPN](#airvpn-fixed-port) |
| Mullvad | No. Mullvad [removed it](https://mullvad.net/en/blog/removing-the-support-for-forwarded-ports) on 1 July 2023 because of abuse. | Works, as a firewalled peer |
| Surfshark, and other VPNs without it | No | Works, as a firewalled peer |

A VPN without port forwarding is still fine for privacy and for downloading popular torrents. Pick one with port forwarding if seeding matters to you.

## How the stack handles it

gluetun requests the port from the provider and keeps it alive. Every time it gets a port, it runs [pf-up.sh](../gluetun/scripts/pf-up.sh), which uses qBittorrent's API to:

- set the listening port to the forwarded port
- bind qBittorrent to the VPN interface (`tun0`)
- turn off random ports and UPnP

When the VPN goes down, [pf-down.sh](../gluetun/scripts/pf-down.sh) sets the port to 0 and binds qBittorrent to the loopback interface, so it can't send anything until the VPN is back. When the port changes after a reconnect, qBittorrent follows on its own.

Both scripts need "Bypass authentication for clients on localhost" in qBittorrent ([recommended-settings.md](recommended-settings.md#qbittorrent-port-8080)). `configure.py` sets it for you.

## Turn it on with Proton VPN

1. **Create a WireGuard configuration:** in your Proton account, open Downloads, WireGuard configuration. Choose a server, and turn on **NAT-PMP (Port Forwarding)** before you download it. Without that switch, the key cannot get a port.
2. **Copy two values** from the file into `.env`: `PrivateKey` into `WIREGUARD_PRIVATE_KEY`, and `Address` into `WIREGUARD_ADDRESSES`.
3. **Set the rest of `.env`:**

   ```text
   VPN_SERVICE_PROVIDER=protonvpn
   VPN_PORT_FORWARDING=on
   PORT_FORWARD_ONLY=on
   ```

   `PORT_FORWARD_ONLY=on` makes gluetun choose only P2P servers, the ones that forward ports.
4. **Restart the VPN and everything inside it:** `docker compose up -d`.
5. **Check it:**

   ```bash
   docker logs gluetun 2>&1 | grep -i "port forwarded"
   docker exec gluetun wget -qO- http://127.0.0.1:8000/v1/portforward
   ```

   Both show the port. In qBittorrent, Settings, Connection shows the same port, and after a few minutes the status bar shows a green globe.

## Other providers with automatic forwarding

Private Internet Access, Perfect Privacy and PrivateVPN work the same way: set `VPN_SERVICE_PROVIDER`, the WireGuard values and `VPN_PORT_FORWARDING=on`. Check the provider's page in the [gluetun wiki](https://github.com/qdm12/gluetun-wiki/tree/main/setup/providers) for anything specific to it.

## AirVPN (fixed port)

AirVPN gives you a fixed port instead of a random one, so gluetun does not request it.

1. Reserve a port at [airvpn.org/ports](https://airvpn.org/ports/).
2. Add it to gluetun's `environment` in `compose.yml`: `- FIREWALL_VPN_INPUT_PORTS=<port>`. This opens gluetun's firewall for that port.
3. In qBittorrent, set Settings, Connection, listening port to the same number.
4. Keep `VPN_PORT_FORWARDING=off`.

## Switching providers

Only `.env` changes: provider, key, address and the two port forwarding values. Run `docker compose up -d` afterwards. On a provider without forwarding, set `VPN_PORT_FORWARDING=off` and `PORT_FORWARD_ONLY=off`.
