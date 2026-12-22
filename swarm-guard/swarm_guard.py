import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

from swarmcheck import real_swarms

DRY_RUN = os.environ.get("DRY_RUN", "false").lower() == "true"
INTERVAL = int(os.environ.get("INTERVAL_MINUTES", "10")) * 60
STUCK_MINUTES = int(os.environ.get("STUCK_MINUTES", "15"))
MIN_REAL_SEEDERS = int(os.environ.get("MIN_REAL_SEEDERS", "1"))
HEALTHY_SEEDERS = int(os.environ.get("HEALTHY_SEEDERS", "5"))
BLOCKLISTED_MIN_SEEDERS = int(os.environ.get("BLOCKLISTED_MIN_SEEDERS", "3"))
PROBE_LIMIT = int(os.environ.get("PROBE_LIMIT", "30"))
MISSING_EVERY_HOURS = float(os.environ.get("MISSING_EVERY_HOURS", "6"))
MISSING_PER_RUN = int(os.environ.get("MISSING_PER_RUN", "6"))
RETRY_HOURS = float(os.environ.get("RETRY_HOURS", "24"))
QBIT = os.environ.get("QBIT_URL", "http://localhost:8080")
STATE = os.environ.get("STATE_FILE", "/data/state.json")
ALLOWED = ("Not enough seeders", "already meets cutoff", "Release in queue", "is already in queue", "Release is blocklisted")
STUCK_STATES = {"metaDL", "stalledDL", "forcedMetaDL"}
DUBBED = re.compile(r"\bdub(bed)?\b", re.I)
BOTH_AUDIO = re.compile(r"dual|multi", re.I)
APPS = [(name, os.environ.get(f"{name.upper()}_URL", default), os.environ.get(f"{name.upper()}_API_KEY", ""))
        for name, default in (("sonarr", "http://localhost:8989"), ("radarr", "http://localhost:7878"))]


def log(*parts):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), *parts, flush=True)


def load_state():
    try:
        return json.load(open(STATE))
    except (OSError, ValueError):
        return {"tried": [], "checked": {}, "last_missing": 0}


def save_state(state):
    if DRY_RUN:
        return
    state["tried"] = state["tried"][-3000:]
    tmp = STATE + ".tmp"
    json.dump(state, open(tmp, "w"))
    os.replace(tmp, STATE)


class Arr:
    def __init__(self, name, url, key):
        self.name, self.url, self.key, self.tv = name, url.rstrip("/"), key, name == "sonarr"

    def call(self, path, method="GET", body=None, timeout=300):
        req = urllib.request.Request(f"{self.url}/api/v3/{path}", method=method,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"X-Api-Key": self.key, "Content-Type": "application/json"})
        raw = urllib.request.urlopen(req, timeout=timeout).read()
        return json.loads(raw) if raw.strip() else None

    def alive(self):
        try:
            self.call("system/status", timeout=10)
            return True
        except Exception:
            return False


def qbit_torrents():
    try:
        return {t["hash"].lower(): t for t in json.loads(urllib.request.urlopen(f"{QBIT}/api/v2/torrents/info", timeout=30).read())}
    except Exception:
        return {}


def usable(release):
    if release.get("protocol") != "torrent":
        return False
    return all(any(a in r for a in ALLOWED) for r in release.get("rejections") or [])


def best_of(scored, tried):
    best = None
    for release, swarm in scored:
        if not swarm or swarm["hash"] in tried or swarm["seeders"] < MIN_REAL_SEEDERS:
            continue
        if any("blocklisted" in r for r in release.get("rejections") or []) and swarm["seeders"] < BLOCKLISTED_MIN_SEEDERS:
            continue
        key = (min(swarm["seeders"], HEALTHY_SEEDERS), release.get("qualityWeight") or 0, swarm["seeders"])
        if best is None or key > best[0]:
            best = (key, release, swarm)
    return best


def search(arr, target):
    if not arr.tv:
        return arr.call(f"release?movieId={target['movie']}")
    if len(target["episodes"]) > 1:
        return arr.call(f"release?seriesId={target['series']}&seasonNumber={target['season']}")
    return arr.call(f"release?episodeId={next(iter(target['episodes'].values()))['id']}")


def grab(arr, label, reason, release, swarm, queue_ids, state):
    what = "season pack" if release.get("fullSeason") else release["quality"]["quality"]["name"]
    log(f"[{arr.name}] {label}: {reason} -> {release['title'][:70]} ({what}, {swarm['seeders']} real seeders, indexer said {release.get('seeders')})"
        + (" [dry run]" if DRY_RUN else ""))
    if DRY_RUN:
        return
    for qid in queue_ids:
        try:
            arr.call(f"queue/{qid}?removeFromClient=true&blocklist=true&skipRedownload=true", "DELETE")
        except urllib.error.HTTPError:
            pass
    arr.call("release", "POST", {"guid": release["guid"], "indexerId": release["indexerId"]})
    state["tried"].append(swarm["hash"])


def original_language(arr, target):
    try:
        item = arr.call(f"series/{target['series']}") if arr.tv else arr.call(f"movie/{target['movie']}")
        return (item.get("originalLanguage") or {}).get("name") or "English"
    except Exception:
        return "English"


def handle(arr, target, state, reason):
    tried = set(state["tried"])
    releases = [r for r in search(arr, target) if usable(r)]
    if original_language(arr, target) != "English":
        releases = [r for r in releases if not DUBBED.search(r["title"]) or BOTH_AUDIO.search(r["title"])]
    if arr.tv:
        wanted = set(target["episodes"])
        releases = [r for r in releases if r.get("fullSeason") or wanted & set(r.get("episodeNumbers") or [])]
    releases.sort(key=lambda r: (-(r.get("seeders") or 0), -(r.get("qualityWeight") or 0)))
    releases = releases[:PROBE_LIMIT]
    if not releases:
        log(f"[{arr.name}] {target['label']}: no usable release ({reason})")
        return
    scored = list(zip(releases, real_swarms(releases)))
    if not arr.tv:
        choice = best_of(scored, tried)
        if choice:
            grab(arr, target["label"], reason, choice[1], choice[2], target.get("queue", []), state)
        else:
            log(f"[{arr.name}] {target['label']}: {len(releases)} releases checked, none with a real seeder ({reason})")
        return
    per_episode = {}
    for number in target["episodes"]:
        per_episode[number] = best_of([(r, s) for r, s in scored if not r.get("fullSeason") and number in (r.get("episodeNumbers") or [])], tried)
    pack = best_of([(r, s) for r, s in scored if r.get("fullSeason")], tried) if len(target["episodes"]) > 1 else None
    uncovered = [n for n, c in per_episode.items() if not c]
    if pack and (pack[2]["seeders"] >= HEALTHY_SEEDERS or len(uncovered) * 2 >= len(per_episode)):
        queue_ids = [e["queue"] for e in target["episodes"].values() if e.get("queue")]
        grab(arr, target["label"], reason, pack[1], pack[2], queue_ids, state)
        return
    for number, choice in sorted(per_episode.items()):
        label = f"{target['label']}E{number:02}"
        if not choice:
            log(f"[{arr.name}] {label}: no release with a real seeder ({reason})")
            continue
        queue = target["episodes"][number].get("queue")
        grab(arr, label, reason, choice[1], choice[2], [queue] if queue else [], state)


def is_stuck(t, now):
    return t["state"] in STUCK_STATES and t["num_seeds"] == 0 and t["progress"] < 1 and now - t["added_on"] >= STUCK_MINUTES * 60


def stuck_targets(arr, torrents, state):
    now, targets = time.time(), {}
    queue = arr.call("queue?pageSize=500&includeEpisode=true")["records"]
    item = (lambda q: q.get("episodeId")) if arr.tv else (lambda q: q.get("movieId"))
    healthy = {item(q) for q in queue if (t := torrents.get((q.get("downloadId") or "").lower())) and not is_stuck(t, now)}
    for q in queue:
        t = torrents.get((q.get("downloadId") or "").lower())
        if not t or not is_stuck(t, now):
            continue
        state["tried"].append(t["hash"].lower())
        if item(q) in healthy:
            log(f"[{arr.name}] {q['title'][:60]}: stuck with no seeders, another download already covers it, removing" + (" [dry run]" if DRY_RUN else ""))
            if not DRY_RUN:
                arr.call(f"queue/{q['id']}?removeFromClient=true&blocklist=true&skipRedownload=true", "DELETE")
            continue
        if arr.tv:
            ep = q.get("episode") or {}
            key = (q["seriesId"], ep.get("seasonNumber", q.get("seasonNumber")))
            g = targets.setdefault(key, {"series": key[0], "season": key[1], "episodes": {}, "label": f"{q['title'].split(' S')[0][:40]} S{(key[1] or 0):02}"})
            g["episodes"][ep.get("episodeNumber", 0)] = {"id": q["episodeId"], "queue": q["id"]}
        else:
            targets[q["movieId"]] = {"movie": q["movieId"], "queue": [q["id"]], "label": q["title"][:60]}
    return list(targets.values())


def missing_targets(arr, state):
    queued = arr.call("queue?pageSize=500")["records"]
    now = time.time()
    if arr.tv:
        queued_eps = {q.get("episodeId") for q in queued}
        seasons = {}
        for e in arr.call("wanted/missing?pageSize=250&monitored=true&includeSeries=true")["records"]:
            if e["id"] in queued_eps or e["seasonNumber"] == 0:
                continue
            key = (e["seriesId"], e["seasonNumber"])
            s = seasons.setdefault(key, {"series": key[0], "season": key[1], "episodes": {},
                                         "label": f"{(e.get('series') or {}).get('title', key[0])} S{key[1]:02}", "key": f"sonarr:{key[0]}:{key[1]}"})
            s["episodes"][e["episodeNumber"]] = {"id": e["id"]}
        targets = list(seasons.values())
    else:
        busy = {q.get("movieId") for q in queued}
        targets = [{"movie": m["id"], "label": f"{m['title']} ({m.get('year')})", "key": f"{arr.name}:{m['id']}"} for m in arr.call("movie")
                   if m.get("monitored") and not m.get("hasFile") and m.get("isAvailable", True) and m["id"] not in busy]
    due = [t for t in targets if now - state["checked"].get(t["key"], 0) > RETRY_HOURS * 3600]
    due.sort(key=lambda t: state["checked"].get(t["key"], 0))
    return due[:MISSING_PER_RUN]


def run_once(state, with_missing):
    torrents = qbit_torrents()
    for name, url, key in APPS:
        if not key:
            continue
        arr = Arr(name, url, key)
        if not arr.alive():
            continue
        try:
            for target in stuck_targets(arr, torrents, state):
                handle(arr, target, state, "stuck with no seeders")
            if with_missing:
                for target in missing_targets(arr, state):
                    state["checked"][target["key"]] = time.time()
                    handle(arr, target, state, "missing, nothing downloading")
        except Exception as e:
            log(f"[{name}] {type(e).__name__}: {e}")
        save_state(state)


def main():
    once = "--once" in sys.argv
    state = load_state()
    log(f"swarm-guard: stuck after {STUCK_MINUTES} min, missing items every {MISSING_EVERY_HOURS} h, dry run {DRY_RUN}")
    while True:
        with_missing = "--missing" in sys.argv or time.time() - state.get("last_missing", 0) > MISSING_EVERY_HOURS * 3600
        run_once(state, with_missing)
        if with_missing and not DRY_RUN:
            state["last_missing"] = time.time()
            save_state(state)
        if once:
            break
        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
