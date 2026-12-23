# media-stack

A self-hosted media server in one Docker Compose file:

- **Jellyfin** to watch
- **Seerr** to request movies and shows
- **Sonarr** and **Radarr** to find and organise them
- **Prowlarr** and **FlareSolverr** for indexers
- **Bazarr** for subtitles
- **qBittorrent** to download

Every app that talks to the internet does it through a **WireGuard VPN with a kill switch**. Optional watchdogs stop the torrent client if anything ever leaks, and quarantine fake media files.

One script wires all the apps together (download client, folders, naming, filters, FlareSolverr, indexers, subtitles), and a ready-made **Homepage** dashboard shows everything live.

![Homepage dashboard of the stack](docs/images/homepage-desktop.webp)

```mermaid
flowchart LR
    subgraph vpn["gluetun network namespace (kill switch)"]
        g["gluetun<br/>WireGuard"]
        q["qBittorrent"]
        p["Prowlarr + FlareSolverr"]
        s["Sonarr"]
        r["Radarr"]
        b["Bazarr"]
        se["Seerr"]
    end
    j["Jellyfin"]
    m[("/media<br/>downloads, tv, movies")]
    you(["You and family"]) --> se
    you --> j
    se --> s & r
    s & r --> p
    s & r --> q
    q --> m
    s & r -->|hardlink| m
    m --> j
    g ==> net(("VPN provider"))
```

## What you get

- **One shared network namespace:** qBittorrent, Prowlarr, FlareSolverr, Sonarr, Radarr, Bazarr and Seerr all use gluetun's. If the VPN is down, they have no internet at all. Torrents, indexer searches and metadata lookups never use your own IP.
- **Hardlinks instead of copies:** downloads and the library share one folder, so an imported episode takes no extra space and keeps seeding.
- **Jellyfin hardening:** the library is read-only, Jellyfin runs with `no-new-privileges`, and it uses hardware transcoding when the host has an Intel or AMD GPU.
- **Private DNS:** DNS goes over TLS to Quad9 inside the VPN.
- **Releases that really exist:** swarm-guard checks the real number of seeders with the torrent trackers, replaces stuck downloads with a release people actually share, and retries missing episodes and films every few hours. See [docs/recommended-settings.md](docs/recommended-settings.md#swarm-guard-no-web-page).
- **Importing your own files:** `media-import` takes episodes or films from your computer, from a web page or the command line, adds them to Sonarr or Radarr, renames them into the library and has Bazarr fetch subtitles. See [Importing your own files](#importing-your-own-files).
- **Dead downloads get replaced:** [Decluttarr](https://github.com/ManiMatter/decluttarr) removes a torrent that stays stalled, slow or stuck on metadata for an hour, blocklists that release and makes Sonarr or Radarr pick another one. Releases with fewer than 3 seeders are never grabbed.
- **Homepage dashboard** on port 3000, with live tiles for every app, the VPN status, the leak check, the media check and the latest requests.
- **`configure.py`** applies the settings in [docs/recommended-settings.md](docs/recommended-settings.md) through each app's API. It is safe to run again.
- **Optional guards** (systemd, on the host):
  - `vpn-guard` checks every minute that qBittorrent's public IP is not yours and that the kill switch is on. On a leak it stops qBittorrent and keeps it stopped until you look.
  - `media-guard` checks every 10 minutes that video files really are video. Executables, scripts, archives and disguised files go to quarantine.

## Requirements

- **A Linux host with Docker Engine and the Compose plugin.** A Proxmox LXC works too; see [Running in a Proxmox LXC](#running-in-a-proxmox-lxc).
- **`/dev/net/tun` on the host.**
- **A VPN subscription supported by [gluetun](https://github.com/qdm12/gluetun-wiki/tree/main/setup/providers), with WireGuard.** You need its private key and address. Port forwarding is optional but makes seeding much better; [docs/port-forwarding.md](docs/port-forwarding.md) explains it and compares Proton VPN, Mullvad, Surfshark and others.
- **Disk space for the library**, ideally one file system for both downloads and media.

## Quick start

```bash
git clone https://github.com/alirezaazadi/media-stack.git
cd media-stack
./setup.sh
```

The first run creates `.env`. Fill it in:

| Variable | What to put |
| --- | --- |
| `TZ` | Your time zone, for example `Europe/Berlin` |
| `PUID`, `PGID` | The user and group that should own the files (`id -u`, `id -g`) |
| `CONFIG_DIR` | Where app settings live, for example `/opt/media-stack/config` |
| `MEDIA_DIR` | The media folder, for example `/srv/media` |
| `LAN_SUBNET` | Your home network, for example `192.168.1.0/24`, so you can reach the apps from your LAN |
| `VPN_SERVICE_PROVIDER` | Your provider's name as gluetun spells it (see [gluetun's provider list](https://github.com/qdm12/gluetun-wiki/tree/main/setup/providers)) |
| `WIREGUARD_PRIVATE_KEY`, `WIREGUARD_ADDRESSES` | From your provider's WireGuard config |
| `SERVER_COUNTRIES` | Country or countries where the VPN should exit, for example `Netherlands` |
| `VPN_PORT_FORWARDING`, `PORT_FORWARD_ONLY` | `on` if your provider supports port forwarding |
| `UPLOAD_LIMIT_KIB` | qBittorrent upload cap in KiB/s (default 5120, about 5 MiB/s) |
| `STATUS_DIR` | Where the guards write their results (default `/var/lib/media-stack`) |
| `HOST_IP`, `HOMEPAGE_ALLOWED_HOSTS`, `QBIT_USERNAME`, `QBIT_PASSWORD` | Filled in by `setup.sh` if left empty |
| `SONARR_API_KEY`, `RADARR_API_KEY`, `PROWLARR_API_KEY`, `BAZARR_API_KEY`, `SEERR_API_KEY` | Filled in by `configure.py`, used by Homepage and Decluttarr |
| `JELLYFIN_API_KEY` | You add it after the Jellyfin wizard |

Then:

```bash
sudo ./setup.sh
docker compose up -d
sudo ./configure.py
```

- **`setup.sh`:**
  - creates the folders with the right owner
  - generates a qBittorrent password (stored in `.env` as `QBIT_PASSWORD`)
  - copies the Homepage template to `CONFIG_DIR/homepage`
  - enables the GPU override for Jellyfin if it finds `/dev/dri`
- **`configure.py`:**
  - waits for the apps, then sets up qBittorrent, Sonarr, Radarr, Prowlarr (FlareSolverr, apps, minimum seeders and the indexers in [docs/indexers.md](docs/indexers.md)) and Bazarr
  - writes the API keys to `.env` and restarts Homepage and Decluttarr, which need them
  - prints a line per step

  Run it with `--no-indexers` to skip the indexer list.

Check that the VPN works. The first command prints the VPN's IP, the second prints yours, and they must differ:

```bash
docker exec gluetun wget -qO- https://api.ipify.org
curl -s https://api.ipify.org
```

## Folder layout

```text
/srv/media
├── downloads
│   ├── incomplete
│   ├── tv
│   └── movies
├── tv
└── movies
```

Every container sees this folder as `/media`. Keep it on one file system so imports are hardlinks, not copies.

## First-time setup

After `configure.py`, three things are left that need you in a browser (`http://<host IP>:<port>`):

| App | Port | What to do |
| --- | --- | --- |
| Sonarr, Radarr, Prowlarr | 8989, 7878, 9696 | Create a login on first visit |
| Jellyfin | 8096 | Run the setup wizard, add the libraries `/media/tv` and `/media/movies`, turn on hardware transcoding, create an API key (Dashboard, API Keys) |
| Seerr | 5055 | Sign in with Jellyfin at `http://<host IP>:8096` (not `localhost`), then add Radarr and Sonarr at `localhost` with the keys from `.env` |

Put the Jellyfin API key in `.env` as `JELLYFIN_API_KEY` and run `sudo ./configure.py` again, so the Jellyfin tile on Homepage works.

**Containers inside the VPN namespace reach each other at `localhost`, never by container name.** All settings are explained in [docs/recommended-settings.md](docs/recommended-settings.md).

## Homepage

Open `http://<host IP>:3000`.

<p align="center"><img src="docs/images/homepage-phone.webp" alt="Homepage on a phone" width="320"></p>

The screenshots show this template with sample data.

- **Layout:**
  - The **Media** group shows Jellyfin (with now playing and the media check), Requests (Seerr counts and the latest requests), qBittorrent and the VPN (exit IP, leak check, kill switch).
  - The **Library** group shows Sonarr, Radarr, Prowlarr and Bazarr.
- **Look:** glass tiles in aurora colours over a photo, with a big clock and a live refresh every 10 seconds (`custom.css`, `custom.js`). To use your own background, replace `images/wall.webp`.
- **Editing:** the files live in `CONFIG_DIR/homepage`; edit them there. `setup.sh` only copies the template on the first install, so to get a newer one, copy the files from `homepage/` over yourself.
- **Before keys exist:** tiles whose key is not in `.env` yet show an error until `configure.py` fills it in. That covers Jellyfin until you add its key.
- **Guard tiles:** the leak check, media check and request list come from the guards below, through a small `guard-status` container that only Homepage can reach.

## Remote access

Do not open ports on your router. Install [Tailscale](https://tailscale.com) on the Docker host instead, and the apps are reachable from your phone, laptop or TV anywhere, for example `http://media:8096` for Jellyfin. Family members can get their own logins that reach only Jellyfin and Seerr.

[docs/remote-access.md](docs/remote-access.md) covers setup, HTTPS with `tailscale serve`, sharing with family through access rules, and a reverse proxy setup for bigger homes.

## Guards (optional, recommended)

```bash
sudo guards/install.sh
```

This installs three systemd timers that write their results to `STATUS_DIR` (default `/var/lib/media-stack`), which Homepage shows:

- **`vpn-guard`** (every minute) checks the torrent client's public IP and the kill switch. On a leak it stops qBittorrent and writes `STATUS_DIR/tripped`. Find out why, then run `sudo rm /var/lib/media-stack/tripped && docker start qbittorrent`.
- **`media-guard`** (every 10 minutes) quarantines fake or dangerous files to `/var/lib/media-guard/quarantine/<date>/`, with no permissions. The list is in `/var/lib/media-guard/quarantine.log`. The installer runs `media-guard --dry-run` first and shows what it would move.
- **`seerr-requests`** (every minute) turns Seerr's request list into titles for the Requests tile.

The status files are also plain Prometheus metrics (`metrics`, `media.prom`). To scrape them from another machine, add `compose.status.yml` to `COMPOSE_FILE` in `.env` (for example `COMPOSE_FILE=compose.yml:compose.status.yml`) and run `docker compose up -d`. That publishes them on port 9339 of the host. `vpn.json` contains your home IP, so keep that port inside your LAN.

## Importing your own files

Episodes or films you already have, from a disk or another computer, go through Sonarr or Radarr like a download: renamed, put in the right folder, shown in Jellyfin and given subtitles by Bazarr.

**From the server**, after copying a folder to `MEDIA_DIR/downloads/import`:

```bash
sudo install -m 755 tools/media-import /usr/local/sbin/
sudo media-import /srv/media/downloads/import/MasterChef --show "MasterChef (US)"
sudo media-import /srv/media/downloads/import/Heat --movie "Heat (1995)"
```

**From your own computer**, `tools/media-import-send` copies the folder over SSH (with `rsync`, so an interrupted copy resumes) and runs the import:

```bash
install -m 755 tools/media-import-send ~/.local/bin/media-import
media-import ~/Videos/MasterChef --show "MasterChef (US)"
```

Add `--delete-originals` to move the imported files on your computer to the Trash afterwards (macOS `trash`). Only files that left the server's import folder go; anything not imported, and anything that isn't a video, stays, and nothing moves after a failed import or with `--dry-run`. The folder goes to the Trash too once nothing else is left in it.

It reads its settings from `~/.config/media-import`: `MEDIA_IMPORT_HOST` (the server's SSH name), `MEDIA_IMPORT_INBOX` (the import folder on that host), `MEDIA_IMPORT_TARGET` (the same folder as the importer sees it, if different), `MEDIA_IMPORT_RUN` (how to run the importer, `sudo /usr/local/sbin/media-import` by default) and `MEDIA_IMPORT_OWNER` (`PUID:PGID`).

What the importer does:

- **Finds the show or film.** Give `--show` or `--movie` with the title as Sonarr or Radarr spell it, or with an ID (`--show tvdb:167751`, `--movie tmdb:949`). Without one, it guesses from the first file name, lists the matching shows or films with their IDs and stops, so the wrong one is never picked. Episodes need `S01E02`-style numbers in their names.
- **One film at a time.** A film can be a folder or the video file itself. A folder with one film plus small extras imports the film; a folder that holds several films is refused with the list of files, so give each file on its own (`sudo media-import /srv/media/downloads/import/Transformers/Bumblebee.2018.mkv --movie tmdb:424783`) or use the web page.
- **Adds it if needed, tracking only your files.** A new show is added with every episode unmonitored, so Sonarr and swarm-guard don't start downloading the seasons you don't have. After the import, only the imported episodes are monitored. `--profile` sets the quality profile (`Any` by default).
- **Imports by moving.** The files are renamed into the library, Jellyfin is told through Sonarr's or Radarr's Jellyfin connection, and the empty import folder is removed.
- **Starts Bazarr.** It syncs Bazarr with Sonarr or Radarr and searches subtitles for the show or film right away instead of waiting for Bazarr's schedule.

`--dry-run` shows what it would import without changing anything. It needs `CONFIG_DIR` and `MEDIA_DIR` in `/etc/default/media-stack`. `media-guard` skips the import folder, so files still being copied in are not quarantined; it checks them once they are in the library.

### As a web page

`media-import --serve` is an upload page: choose a folder (a show, any seasons, or several films) or the file of a film, and it uploads only the video files, in 32 MB pieces. A show folder gets one card; in any other folder every video gets its own card with its own search, so a folder of twelve films becomes twelve cards. Imports queue: press **Import** on several cards and they run one after another (two files can't be queued for the same film at once). Every file gets its card as soon as the upload starts, showing how much of it has arrived, so you can pick the titles while it uploads. **Pause** holds the upload and **Resume** carries on; **Cancel upload** stops it and deletes what it already copied to the server. **Delete** on a card removes that file and the upload skips it. An interrupted upload carries on where it stopped when you pick the same folder again; files from it that were imported, or deleted on the page, in the last 7 days are left out (`.finished.json` in the import folder), so duplicates you threw away don't come back. A tab left open across an update says so and asks to be reloaded. The search box starts with the file name cleaned up (dots, dashes and underscores become spaces; quality, source, codec and episode tags are dropped), so the right match is usually near the top. Pick it and press **Preview** or **Import**; the log shows on the page. In Chrome or Edge, a box lets **Choose a folder** also delete the files on your computer once they are imported (only the files that import moved into the library; anything not imported or deleted from the page stays). After an import, the page keeps checking and shows whether the files are in the library, whether Jellyfin shows them (the importer asks Jellyfin to scan the folder right away) and which subtitles Bazarr has found or is still looking for. Uploads stop while the media drive has less than 20 GB free, and a folder can't be imported until every file has arrived.

1. **Protect it** like the remove page, in `/etc/default/media-stack`: `MEDIA_IMPORT_ALLOW=<IP of your reverse proxy>` or `MEDIA_IMPORT_PASSWORD=<a long password>` (user `admin`). It refuses to start without either. Keep it off the internet.
2. **Run it:**

   ```bash
   sudo install -m 644 tools/media-import-web.service /etc/systemd/system/
   sudo systemctl enable --now media-import-web
   ```

   It listens on port 8098 (`MEDIA_IMPORT_LISTEN`).
3. **Homepage** has an "Import media" tile in the Media group. For Jellyfin's side menu, add `{"name": "Import media", "icon": "upload", "url": "http://<host>:8098"}` to `menuLinks`, as for the remove page below.

## Removing a movie or show

Deleting a movie in Radarr removes only the library copy. Its torrent keeps seeding from the download folder, and because the two are hardlinks, the disk space comes back only when both are gone. [tools/media-remove](tools/media-remove) deletes everything in one go:

- the library folder, through Radarr or Sonarr
- every torrent downloaded for it, with its downloaded files, from qBittorrent
- its entry in Seerr, so it can be requested again

```bash
sudo install -m 755 tools/media-remove /usr/local/sbin/
sudo media-remove --dry-run "Heart of the Beast"
sudo media-remove "Heart of the Beast"
```

- **What it shows first:** the folder, the torrents and the Seerr entry it will delete. It deletes only after you type `yes`; add `--yes` for scripts.
- **Partial titles:** a partial title is fine; if it matches more than one movie or show, it lists them so you can use the full title.
- **Shows:** it removes a whole show, not single seasons.
- **Where it looks:** it reads `CONFIG_DIR` from `/etc/default/media-stack`, which `guards/install.sh` writes, or from the environment.

### As a web page, on Homepage and in Jellyfin

`media-remove --serve` shows the same thing as a page: every movie and show, a search box that filters as you type and tolerates typos, checkboxes to remove several at once, and a popup that lists what will be deleted and asks before deleting.

1. **Protect it.** In `/etc/default/media-stack`, set one of these; the page refuses to start without either:
   - `MEDIA_REMOVE_PASSWORD=<a long password>`: the page asks for it, with the user name `admin`. Keep the file private: `sudo chmod 600 /etc/default/media-stack`.
   - `MEDIA_REMOVE_ALLOW=<IP of your reverse proxy>`: only that address may open it. Use this when a reverse proxy with its own login and HTTPS sits in front.
   
   Either way, never publish the page to the internet. Behind a reverse proxy, also limit it to your home network and VPN range (in Caddy, `remote_ip 192.168.1.0/24 100.64.0.0/10` with a 403 for everyone else).
2. **Run it:**

   ```bash
   sudo install -m 644 tools/media-remove-web.service /etc/systemd/system/
   sudo systemctl enable --now media-remove-web
   ```

   It listens on port 8099 (`MEDIA_REMOVE_LISTEN`).
3. **Homepage:** the template already has a "Remove media" tile in the Media group.
4. **Jellyfin side menu (optional):** Jellyfin can add [custom links](https://jellyfin.org/docs/general/clients/web-config/) to its menu.
   1. Copy its web config out:

      ```bash
      mkdir -p "$CONFIG_DIR/jellyfin-web"
      docker exec jellyfin cat /usr/share/jellyfin/web/config.json > "$CONFIG_DIR/jellyfin-web/config.json"
      ```

   2. In that file, set `"menuLinks": [{"name": "Remove media", "icon": "delete", "url": "http://<host>:8099"}]`.
   3. Add `- ${CONFIG_DIR}/jellyfin-web/config.json:/usr/share/jellyfin/web/config.json:ro` to the Jellyfin volumes in `compose.yml`, and run `docker compose up -d jellyfin`.

   The link shows for every Jellyfin user, but only people with the password get past it. After a Jellyfin update, copy the config again, so new defaults are not lost.

Without it, cleanup still happens on its own for finished downloads: qBittorrent stops seeding at its share limits, then Radarr and Sonarr ("Remove Completed") delete the torrent and its downloaded copy. The library copy stays until you remove it.

## Running in a Proxmox LXC

Give the container a bind mount for the media disk, plus these lines in `/etc/pve/lxc/<id>.conf`:

```text
features: nesting=1,keyctl=1
lxc.cgroup2.devices.allow: c 10:200 rwm
lxc.mount.entry: /dev/net/tun dev/net/tun none bind,create=file
lxc.cgroup2.devices.allow: c 226:* rwm
lxc.mount.entry: /dev/dri dev/dri none bind,optional,create=dir
```

The last two lines are only for GPU transcoding.

## Updating

Change the image tags in `compose.yml` (they are pinned to versions known to work together), then:

```bash
docker compose pull && docker compose up -d
```

## Troubleshooting

- **An app cannot reach another app:** inside the VPN namespace, use `localhost:<port>`. From Seerr to Jellyfin, use the host's LAN IP.
- **You cannot open the web UIs:** `LAN_SUBNET` must match your network, because gluetun's firewall only allows replies to it.
- **Prowlarr shows indexers as failing right after the VPN reconnects:** old connections were cut. Click "Test All Indexers"; it clears in a few minutes on its own anyway.
- **qBittorrent shows no speed:** check `docker logs gluetun`. If the tunnel is down, nothing moves, and that is the kill switch working.
- **A download sits at 0% for hours:** nobody is seeding it. Decluttarr gives up on it after about an hour and Radarr or Sonarr grabs another release; `docker logs decluttarr` shows the strikes. If every release is dead or blocked, the item stays missing and Radarr or Sonarr try again on their own later.
- **Seeking freezes in Firefox:** the browser cannot play 10-bit HEVC properly. Use Safari, Chrome or a native Jellyfin app.

## Legal

This repository contains configuration for open-source software. [docs/indexers.md](docs/indexers.md) lists public indexers that come built into Prowlarr; many of them link to copyrighted material. Use this stack only for content you have the right to download and share, and follow the laws where you live.

## License

[MIT](LICENSE), except the background photo `homepage/images/wall.webp`: [original by Tianxiang Ji](https://unsplash.com/photos/a-green-and-blue-aurora-bore-over-a-body-of-water-Nc2XBdlurY0), colours adjusted, under the [Unsplash License](https://unsplash.com/license).
