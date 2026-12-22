# Recommended settings

These are the settings this stack was tuned with. `configure.py` applies the qBittorrent, Sonarr, Radarr, Prowlarr and Bazarr parts for you; this page explains them and covers what is left to do by hand.

## qBittorrent (port 8080)

Settings, Downloads:

- Default save path: `/media/downloads`
- Keep incomplete torrents in: `/media/downloads/incomplete`
- Excluded file names: turn it on and paste this list. Torrents that try to ship these files never get them on disk.

```text
*.exe
*.scr
*.bat
*.cmd
*.com
*.pif
*.msi
*.msp
*.lnk
*.url
*.hta
*.vbs
*.vbe
*.js
*.jse
*.wsf
*.wsh
*.ps1
*.psm1
*.reg
*.dll
*.sys
*.cpl
*.jar
*.apk
*.app
*.dmg
*.pkg
*.deb
*.rpm
*.sh
*.appimage
*.iso
*.img
*.vhd
*.zip
*.rar
*.r[0-9][0-9]
*.7z
*.cab
*.html
*.htm
```

Settings, Connection: leave the port as is. If your VPN supports port forwarding, gluetun sets it for you ([port-forwarding.md](port-forwarding.md)).

Settings, Speed: cap the upload to something your line can spare (for example 5 MiB/s), and leave download unlimited.

Settings, BitTorrent, Seeding limits: when ratio reaches 0.5, seeding time reaches 1440 minutes (1 day) or the torrent has uploaded nothing for 360 minutes, **Stop torrent**. Sonarr and Radarr then remove the finished torrent, while the hardlinked library copy stays.

Settings, Advanced:

- **Network interface:** `tun0`. If the VPN goes down, qBittorrent stops instead of using any other route.
- **Web UI authentication:** turn on "Bypass authentication for clients on localhost". The port-forwarding hooks and vpn-guard talk to qBittorrent from inside its namespace.

Set categories `tv` and `movies` with save paths `/media/downloads/tv` and `/media/downloads/movies`.

Under BitTorrent, Torrent Queueing, turn on "Do not count slow torrents in these limits" (download rate threshold 20 KiB/s, timer 120 s). Otherwise torrents with no reachable seeders hold the active-download slots and good downloads wait in the queue behind them. Keep the active limits small (4 downloads, 2 uploads, 8 torrents): every active torrent costs memory and random disk reads, and a small server or a USB disk falls over long before the network is full.

Under Advanced, set Disk IO type to "POSIX-compliant". The default memory-maps every file, so qBittorrent's memory grows with the size of what it is downloading and seeding. In a container with a memory limit that ends in constant swapping, and the disk becomes too busy for anything else. `compose.yml` also caps qBittorrent at 2 GB and FlareSolverr at 1.5 GB, so if either one grows anyway, only that container restarts.

## Prowlarr (port 9696)

1. **FlareSolverr:** Settings, Indexers, add an indexer proxy:
   - type FlareSolverr
   - host `http://localhost:8191`
   - tag `cloudflare`

   Put the same tag on indexers that sit behind Cloudflare.
2. **Indexers:** `configure.py` adds the ones in [indexers.md](indexers.md). Add any others you have access to, and test them.
3. **Apps:** Settings, Apps, add Sonarr and Radarr:
   - Prowlarr server: `http://localhost:9696`
   - Sonarr: `http://localhost:8989`
   - Radarr: `http://localhost:7878`
   - API key: from each app's Settings, General

   Prowlarr then keeps their indexer lists in sync.
4. **Minimum seeders:** Settings, Apps, Sync Profiles, edit "Standard" and set Minimum Seeders to `3`. Prowlarr copies it to every indexer in Sonarr and Radarr. The default of 1 lets them grab releases whose seed count on the indexer is old or wrong, and those often never start.

## Sonarr (8989) and Radarr (7878)

1. **Root folder:** Media Management, `/media/tv` for Sonarr, `/media/movies` for Radarr.
2. **Renaming:** turn on Rename Episodes or Rename Movies, and turn on "Use Hardlinks instead of Copy". Formats that Jellyfin likes:
   - Sonarr standard episode: `{Series Title} - S{season:00}E{episode:00} - {Episode Title} {Quality Full}`
   - Radarr movie: `{Movie Title} ({Release Year}) {Quality Full}`
3. **Download client:** Download Clients, qBittorrent:
   - host `localhost`, port `8080`
   - category `tv` or `movies`
   - turn on "Remove Completed"
4. **Release profile:** Settings, Profiles, Release Profiles, add one named "Block executables and scams" with these two regular expressions under **Must not contain**:

   ```text
   /\.(exe|scr|bat|cmd|msi|lnk|vbs|ps1|pif|zipx|com|hta|jar)\b/i
   /\b(password(ed)?|keygen|codec[ ._-]?pack)\b/i
   ```

5. **Quality profiles:** the built-in "Any" profile accepts the first release of any quality, even 480p. Pick HD-1080p (or your own) as the default.
6. **Block YTS and YIFY (Radarr):** their small re-encodes are the most common disguise for fakes, for example a "YTS" 4K file whose only audio track is a dub. Radarr can't hear audio and judges language from the release name, so such a file looks fine to it.
   1. Settings, Custom Formats, add one named "Block YTS and YIFY" with two **Release Title** conditions (either one matching is enough):

      ```text
      \b(YTS|YIFY)\b
      ^.+\(\d{4}\) \[(480p|720p|1080p|2160p)\] \[(WEB|WEBRip|BluRay|BRRip)\]
      ```

      The second matches YTS's bracket naming, which copies use without saying "YTS".
   2. In every quality profile, give it a score of `-10000` and keep "Minimum Custom Format Score" at `0`. Radarr then never grabs these releases.
7. **Block full Blu-ray discs (Radarr):** some releases are a whole disc copy (`BDMV` folders, menus, hundreds of small files, often 40 to 90 GB) instead of one movie file. Radarr imports only one stream from them, Jellyfin plays them badly, and the "Any" profile accepts them. Import the [BR-DISK custom format from the TRaSH guides](https://trash-guides.info/Radarr/Radarr-collection-of-custom-formats/#br-disk) (Settings, Custom Formats, Import) and give it `-10000` in every profile, like the rule above.

## Decluttarr (no web page)

Sonarr and Radarr grab one release and then wait for it forever, even when it has no seeders. Decluttarr checks the queue every 10 minutes and gives each bad download a strike. After 6 strikes in a row (about an hour) it removes the torrent and its files, blocklists that release and asks Sonarr or Radarr to search again, so they pick the next best release. It acts on downloads that are:

- stalled with no peers, or stuck on "downloading metadata"
- slower than 100 KB/s
- failed, or failed to import for the reasons listed in `compose.yml` (a fake or unwanted file, for example)

It also removes queue entries whose files are gone. It is configured in `compose.yml` and needs only the Sonarr and Radarr API keys from `.env`. To see what it would do without letting it act, set `TEST_RUN: "True"` and run `docker compose up -d decluttarr`.

## swarm-guard (no web page)

The seeder counts that indexers show are often stale or invented: a release listed with 30 seeders can have nobody sharing it. Sonarr and Radarr trust those numbers, grab a dead torrent, Decluttarr throws it away after an hour, and they grab the next dead one. Worse, an episode or film whose download was removed stays missing until something new appears, because Sonarr and Radarr don't search old items again on their own.

swarm-guard fixes both. It runs inside the VPN and asks the torrent trackers directly how many real seeders each release has (a "scrape"):

- **Every 10 minutes:** a download that has had no seeder for 15 minutes is replaced with the best release that really has seeders. It prefers more real seeders first (up to 5), then better quality. When several episodes of a season are stuck or missing, a season pack wins if it is well seeded or the single episodes are not.
- **Every 6 hours:** up to 6 missing seasons or films with nothing downloading get the same treatment, so the backlog is retried without you.
- It only ever picks releases Sonarr or Radarr would accept anyway. The exceptions are "not enough seeders" (it knows better) and "blocklisted", which it accepts only with at least 3 real seeders. For a show or film not originally in English it skips dub-only releases; dual- and multi-audio stay allowed.
- A stuck download whose episode or film is already covered by another download (a season pack, for example) is simply removed.
- It remembers what it tried in `CONFIG_DIR/swarm-guard/state.json` and never picks the same torrent twice.

`docker logs swarm-guard` shows each decision with the real and the claimed seeder count. To see what it would do without changing anything:

```bash
docker run --rm --network container:gluetun -v ./swarm-guard:/app:ro -w /app -e DRY_RUN=true \
  -e SONARR_API_KEY -e RADARR_API_KEY python:3.13-alpine python swarm_guard.py --once --missing
```

Settings (environment variables): `STUCK_MINUTES` (15), `INTERVAL_MINUTES` (10), `MISSING_EVERY_HOURS` (6), `MISSING_PER_RUN` (6), `RETRY_HOURS` (24), `MIN_REAL_SEEDERS` (1), `HEALTHY_SEEDERS` (5), `BLOCKLISTED_MIN_SEEDERS` (3), `PROBE_LIMIT` (30 releases per item).

## Bazarr (6767)

Under Settings, Sonarr and Settings, Radarr, connect each app:

- address `localhost`
- ports `8989` and `7878`
- their API keys

Then choose your subtitle languages and providers.

For Persian, enable Subf2m and Subsource next to OpenSubtitles; they have far more Persian subtitles. Subf2m needs a browser user agent in its provider settings (any current Chrome or Firefox one). Without it Bazarr disables Subf2m with "ConfigurationError" and retries only every 12 hours.

When a subtitle turns out broken (cut off, out of sync), remove it from the movie's History in Bazarr with **Add to blacklist**. Bazarr then deletes it, downloads the next best one, and never "upgrades" back to the broken one.

## Jellyfin (8096)

1. **Libraries:** add Shows at `/media/tv` and Movies at `/media/movies`.
2. **Hardware transcoding:** if `setup.sh` found a GPU, go to Dashboard, Playback, Transcoding.
   - Intel: choose Intel QuickSync (QSV) or VAAPI with device `/dev/dri/renderD128`.
   - Turn on hardware decoding for the codecs your GPU supports.
3. **Users:** create one per person. Give non-admin users access only to the libraries they need.

Browsers that cannot play MKV with 10-bit HEVC (Firefox, for example) get a remux and may stall when seeking. Safari and the native Jellyfin apps play those files directly.

## Seerr (5055)

1. **Jellyfin:** sign in with your Jellyfin admin account. Use `http://<host LAN IP>:8096`, not `localhost` or `jellyfin`: Seerr lives in the VPN namespace and cannot resolve container names.
2. **Radarr and Sonarr:** add them at `localhost:7878` and `localhost:8989` with their API keys, quality profiles and root folders.
3. **Users:** import your Jellyfin users and give them the Request permission. Auto-approve is optional.
