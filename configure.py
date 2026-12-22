#!/usr/bin/env python3
import http.cookiejar
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ENV_FILE = os.path.join(HERE, ".env")
HOST = os.environ.get("CONFIGURE_HOST", "127.0.0.1")
FORCE = "--force" in sys.argv
RESULTS = []
BLOCK_RELEASES = [
    r"/\.(exe|scr|bat|cmd|msi|lnk|vbs|ps1|pif|zipx|com|hta|jar)\b/i",
    r"/\b(password(ed)?|keygen|codec[ ._-]?pack)\b/i",
]
EXCLUDED_FILES = ("*.exe *.scr *.bat *.cmd *.com *.pif *.msi *.msp *.lnk *.url *.hta *.vbs *.vbe *.js *.jse *.wsf *.wsh "
                  "*.ps1 *.psm1 *.reg *.dll *.sys *.cpl *.jar *.apk *.app *.dmg *.pkg *.deb *.rpm *.sh *.appimage *.iso "
                  "*.img *.vhd *.zip *.rar *.r[0-9][0-9] *.7z *.cab *.html *.htm").split()
ARR = {
    "sonarr": {"port": 8989, "root": "/media/tv", "category_field": "tvCategory", "category": "tv",
               "naming": {"renameEpisodes": True, "replaceIllegalCharacters": True,
                          "standardEpisodeFormat": "{Series Title} - S{season:00}E{episode:00} - {Episode Title} {Quality Full}",
                          "dailyEpisodeFormat": "{Series Title} - {Air-Date} - {Episode Title} {Quality Full}",
                          "animeEpisodeFormat": "{Series Title} - S{season:00}E{episode:00} - {Episode Title} {Quality Full}",
                          "seriesFolderFormat": "{Series Title}", "seasonFolderFormat": "Season {season}"}},
    "radarr": {"port": 7878, "root": "/media/movies", "category_field": "movieCategory", "category": "movies",
               "naming": {"renameMovies": True, "replaceIllegalCharacters": True,
                          "standardMovieFormat": "{Movie Title} ({Release Year}) {Quality Full}",
                          "movieFolderFormat": "{Movie Title} ({Release Year})"}},
}


def read_env():
    env = {}
    for line in open(ENV_FILE):
        if "=" in line and not line.startswith("#"):
            k, v = line.rstrip("\n").split("=", 1)
            env[k] = v
    return env


def set_env(key, value):
    lines = open(ENV_FILE).read().splitlines()
    found = False
    for i, line in enumerate(lines):
        if line.startswith(key + "="):
            lines[i] = f"{key}={value}"
            found = True
    if not found:
        lines.append(f"{key}={value}")
    with open(ENV_FILE, "w") as f:
        f.write("\n".join(lines) + "\n")


def step(name, fn):
    try:
        RESULTS.append((name, fn() or "ok"))
    except Exception as e:
        detail = e.read().decode(errors="replace")[:300] if isinstance(e, urllib.error.HTTPError) else str(e)
        RESULTS.append((name, f"FAILED: {type(e).__name__} {detail}"))


def call(port, path, key=None, method="GET", body=None, prefix="/api/v3", opener=None, form=False):
    url = f"http://{HOST}:{port}{prefix}{path}"
    headers = {"X-Api-Key": key} if key else {}
    data = None
    if body is not None:
        if form:
            data = urllib.parse.urlencode(body).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        else:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with (opener or urllib.request.build_opener()).open(req, timeout=60) as r:
        raw = r.read()
    try:
        return json.loads(raw) if raw else None
    except ValueError:
        return raw.decode(errors="replace")


def wait(port, path, label):
    for _ in range(90):
        try:
            urllib.request.urlopen(f"http://{HOST}:{port}{path}", timeout=5)
            return
        except urllib.error.HTTPError:
            return
        except Exception:
            time.sleep(2)
    raise RuntimeError(f"{label} did not start on port {port}")


def arr_key(config, app):
    path = os.path.join(config, app, "config.xml")
    return re.search(r"<ApiKey>([^<]+)</ApiKey>", open(path).read()).group(1)


def bazarr_key(config):
    text = open(os.path.join(config, "bazarr", "config", "config.yaml")).read()
    auth = text.split("\nauth:", 1)[1]
    return re.search(r"\n\s+apikey:\s*'?([0-9a-f]{32})", auth).group(1)


def seerr_key(config):
    return json.load(open(os.path.join(config, "seerr", "settings.json")))["main"]["apiKey"]


def fields(item, values):
    for f in item["fields"]:
        if f["name"] in values:
            f["value"] = values[f["name"]]
    return item


def save_query(path):
    return path + ("?forceSave=true" if FORCE else "")


def qbittorrent(env):
    jar = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    wait(8080, "/", "qBittorrent")
    ok = call(8080, "/auth/login", method="POST", prefix="/api/v2", opener=jar, form=True,
              body={"username": env["QBIT_USERNAME"], "password": env["QBIT_PASSWORD"]})
    if ok not in (None, "", "Ok."):
        raise RuntimeError("login failed, check QBIT_USERNAME and QBIT_PASSWORD")
    prefs = {
        "save_path": "/media/downloads", "temp_path": "/media/downloads/incomplete", "temp_path_enabled": True,
        "excluded_file_names_enabled": True, "excluded_file_names": "\n".join(EXCLUDED_FILES),
        "max_ratio_enabled": True, "max_ratio": 0.5, "max_seeding_time_enabled": True, "max_seeding_time": 1440,
        "max_inactive_seeding_time_enabled": True, "max_inactive_seeding_time": 360,
        "max_ratio_act": 0, "up_limit": int(env.get("UPLOAD_LIMIT_KIB") or 5120) * 1024, "dl_limit": 0,
        "current_network_interface": "tun0", "bypass_local_auth": True,
        "dont_count_slow_torrents": True, "slow_torrent_dl_rate_threshold": 20, "slow_torrent_ul_rate_threshold": 10,
        "slow_torrent_inactive_timer": 120, "max_active_downloads": 4, "max_active_uploads": 2, "max_active_torrents": 8,
        "disk_io_type": 2,
    }
    call(8080, "/app/setPreferences", method="POST", prefix="/api/v2", opener=jar, form=True,
         body={"json": json.dumps(prefs)})
    existing = call(8080, "/torrents/categories", prefix="/api/v2", opener=jar) or {}
    for name in ("tv", "movies"):
        if name not in existing:
            call(8080, "/torrents/createCategory", method="POST", prefix="/api/v2", opener=jar, form=True,
                 body={"category": name, "savePath": f"/media/downloads/{name}"})
    return "settings, blocked file types and categories applied"


def arr(app, key, env):
    cfg = ARR[app]
    port = cfg["port"]
    wait(port, "/ping", app)
    done = []
    if not any(r["path"].rstrip("/") == cfg["root"] for r in call(port, "/rootfolder", key)):
        call(port, "/rootfolder", key, "POST", {"path": cfg["root"]})
        done.append("root folder")
    naming = call(port, "/config/naming", key)
    naming.update(cfg["naming"])
    call(port, f"/config/naming/{naming['id']}", key, "PUT", naming)
    mm = call(port, "/config/mediamanagement", key)
    mm["copyUsingHardlinks"] = True
    call(port, f"/config/mediamanagement/{mm['id']}", key, "PUT", mm)
    done.append("naming and hardlinks")
    if not any(d["implementation"] == "QBittorrent" for d in call(port, "/downloadclient", key)):
        schema = next(s for s in call(port, "/downloadclient/schema", key) if s["implementation"] == "QBittorrent")
        client = fields(schema, {"host": "localhost", "port": 8080, "username": env["QBIT_USERNAME"],
                                 "password": env["QBIT_PASSWORD"], cfg["category_field"]: cfg["category"]})
        client.update(name="qBittorrent", enable=True, removeCompletedDownloads=True, removeFailedDownloads=True)
        call(port, save_query("/downloadclient"), key, "POST", client)
        done.append("qBittorrent client")
    if not any(p.get("name") == "Block executables and scams" for p in call(port, "/releaseprofile", key)):
        call(port, "/releaseprofile", key, "POST", {"name": "Block executables and scams", "enabled": True,
                                                    "required": [], "ignored": BLOCK_RELEASES, "indexerId": 0, "tags": []})
        done.append("release filter")
    return ", ".join(done)


P1 = "/api/v1"


def cloudflare_tag(key):
    wait(9696, "/ping", "Prowlarr")
    tags = {t["label"]: t["id"] for t in call(9696, "/tag", key, prefix=P1)}
    if "cloudflare" not in tags:
        tags["cloudflare"] = call(9696, "/tag", key, "POST", {"label": "cloudflare"}, prefix=P1)["id"]
    return tags["cloudflare"]


def prowlarr_proxy(key):
    if any(x["implementation"] == "FlareSolverr" for x in call(9696, "/indexerproxy", key, prefix=P1)):
        return "already set"
    schema = next(s for s in call(9696, "/indexerproxy/schema", key, prefix=P1) if s["implementation"] == "FlareSolverr")
    proxy = fields(schema, {"host": "http://localhost:8191", "requestTimeout": 60})
    proxy.update(name="FlareSolverr", tags=[cloudflare_tag(key)])
    call(9696, save_query("/indexerproxy"), key, "POST", proxy, prefix=P1)
    return "FlareSolverr added for sites tagged cloudflare"


def prowlarr_apps(key, keys):
    wait(9696, "/ping", "Prowlarr")
    apps = {a["implementation"] for a in call(9696, "/applications", key, prefix=P1)}
    added = []
    for name, port in (("Sonarr", 8989), ("Radarr", 7878)):
        if name in apps:
            continue
        schema = next(s for s in call(9696, "/applications/schema", key, prefix=P1) if s["implementation"] == name)
        app = fields(schema, {"prowlarrUrl": "http://localhost:9696", "baseUrl": f"http://localhost:{port}",
                              "apiKey": keys[name.lower()]})
        for f in app["fields"]:
            if f["name"] == "syncCategories":
                f["value"] = [c for c in f["value"] if not 6000 <= c < 7000]
        app.update(name=name, syncLevel="fullSync")
        call(9696, save_query("/applications"), key, "POST", app, prefix=P1)
        added.append(name)
    return f"syncs indexers to {', '.join(added)}" if added else "already set"


def prowlarr_seeders(key, minimum=3):
    profiles = call(9696, "/appprofile", key, prefix=P1)
    low = [p for p in profiles if p["minimumSeeders"] < minimum]
    for p in low:
        p["minimumSeeders"] = minimum
        call(9696, f"/appprofile/{p['id']}", key, "PUT", p, prefix=P1)
    if low:
        call(9696, "/command", key, "POST", {"name": "ApplicationIndexerSync"}, prefix=P1)
    return f"releases need at least {minimum} seeders"


def prowlarr_indexers(key):
    cf = cloudflare_tag(key)
    have = {(i.get("definitionName") or "").lower() for i in call(9696, "/indexer", key, prefix=P1)}
    schemas = {(s.get("definitionName") or "").lower(): s for s in call(9696, "/indexer/schema", key, prefix=P1)}
    added, skipped = [], []
    for want in json.load(open(os.path.join(HERE, "prowlarr", "indexers.json"))):
        name = want["definition"].lower()
        if name in have:
            continue
        if name not in schemas:
            skipped.append(f"{name} (not in this Prowlarr)")
            continue
        idx = schemas[name]
        idx.update(enable=True, priority=want["priority"], appProfileId=1, tags=[cf] if want["flaresolverr"] else [])
        try:
            call(9696, save_query("/indexer"), key, "POST", idx, prefix=P1)
            added.append(name)
        except urllib.error.HTTPError as e:
            skipped.append(f"{name} (test failed: HTTP {e.code})")
    result = f"added: {', '.join(added) or 'none'}"
    if skipped:
        result += f"; skipped: {', '.join(skipped)}"
    if skipped and not added:
        raise RuntimeError(result)
    return result


def bazarr(key, keys):
    wait(6767, "/", "Bazarr")
    body = {
        "settings-general-use_sonarr": "true", "settings-general-use_radarr": "true",
        "settings-sonarr-ip": "localhost", "settings-sonarr-port": "8989", "settings-sonarr-apikey": keys["sonarr"],
        "settings-radarr-ip": "localhost", "settings-radarr-port": "7878", "settings-radarr-apikey": keys["radarr"],
    }
    call(6767, "/system/settings", key, "POST", body, prefix="/api", form=True)
    s = call(6767, "/system/settings", key, prefix="/api")
    if not (s["general"]["use_sonarr"] and s["sonarr"]["apikey"] == keys["sonarr"]):
        raise RuntimeError("settings did not stick")
    return "connected to Sonarr and Radarr"


def main():
    if os.geteuid() != 0 and "--no-root" not in sys.argv:
        sys.exit("Run as root (sudo ./configure.py): it reads the apps' config files.")
    env = read_env()
    config = env["CONFIG_DIR"]
    keys = {}
    for app in ("sonarr", "radarr", "prowlarr"):
        for _ in range(60):
            try:
                keys[app] = arr_key(config, app)
                break
            except (OSError, AttributeError):
                time.sleep(2)
    for name, fn in (("bazarr", bazarr_key), ("seerr", seerr_key)):
        try:
            keys[name] = fn(config)
        except Exception:
            pass
    missing = [a for a in ("sonarr", "radarr", "prowlarr") if a not in keys]
    if missing:
        sys.exit(f"No API key yet for {', '.join(missing)}. Start the stack (docker compose up -d) and try again.")

    step("qBittorrent", lambda: qbittorrent(env))
    for app in ("sonarr", "radarr"):
        step(app.capitalize(), lambda app=app: arr(app, keys[app], env))
    step("Prowlarr FlareSolverr", lambda: prowlarr_proxy(keys["prowlarr"]))
    step("Prowlarr apps", lambda: prowlarr_apps(keys["prowlarr"], keys))
    if "--no-indexers" not in sys.argv:
        step("Prowlarr indexers", lambda: prowlarr_indexers(keys["prowlarr"]))
    step("Prowlarr seeders", lambda: prowlarr_seeders(keys["prowlarr"]))
    if "bazarr" in keys:
        step("Bazarr", lambda: bazarr(keys["bazarr"], keys))
    else:
        RESULTS.append(("Bazarr", "FAILED: no API key yet, start Bazarr and run again"))

    for app, var in (("sonarr", "SONARR_API_KEY"), ("radarr", "RADARR_API_KEY"), ("prowlarr", "PROWLARR_API_KEY"),
                     ("bazarr", "BAZARR_API_KEY"), ("seerr", "SEERR_API_KEY")):
        if app in keys:
            set_env(var, keys[app])
    RESULTS.append(("API keys", "written to .env"))
    if "--no-restart" not in sys.argv:
        r = subprocess.run(["docker", "compose", "up", "-d", "homepage", "decluttarr"], cwd=HERE, capture_output=True, text=True)
        RESULTS.append(("Homepage, Decluttarr", "restarted with the new keys" if r.returncode == 0 else f"FAILED: {r.stderr.strip()[-200:]}"))

    width = max(len(n) for n, _ in RESULTS)
    for name, result in RESULTS:
        print(f"{name:<{width}}  {result}")
    if not env.get("JELLYFIN_API_KEY"):
        print("\nNext: finish the Jellyfin and Seerr setup in their web pages, create an API key in Jellyfin "
              "(Dashboard, API Keys), put it in .env as JELLYFIN_API_KEY and run sudo ./configure.py again.")
    sys.exit(1 if any(r.startswith("FAILED") for _, r in RESULTS) else 0)


if __name__ == "__main__":
    main()
