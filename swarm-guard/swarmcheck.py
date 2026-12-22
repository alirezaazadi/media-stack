import base64
import hashlib
import random
import socket
import struct
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

TRACKERS = [
    ("tracker.opentrackr.org", 1337),
    ("open.demonii.com", 1337),
    ("open.stealth.si", 80),
    ("tracker.torrent.eu.org", 451),
    ("exodus.desync.com", 6969),
    ("tracker.theoks.net", 6969),
]
BATCH = 70


def bdecode(data, i=0):
    c = data[i:i + 1]
    if c == b"i":
        j = data.index(b"e", i)
        return int(data[i + 1:j]), j + 1
    if c in (b"l", b"d"):
        i += 1
        items = []
        while data[i:i + 1] != b"e":
            start = i
            value, i = bdecode(data, i)
            items.append((value, start, i))
        if c == b"l":
            return [v for v, _, _ in items], i + 1
        result = {}
        for n in range(0, len(items), 2):
            result[items[n][0]] = items[n + 1][0]
            result[(items[n][0], "span")] = (items[n + 1][1], items[n + 1][2])
        return result, i + 1
    colon = data.index(b":", i)
    length = int(data[i:colon])
    return data[colon + 1:colon + 1 + length], colon + 1 + length


def parse_magnet(link):
    query = urllib.parse.parse_qs(urllib.parse.urlparse(link).query)
    xt = next((x for x in query.get("xt", []) if x.lower().startswith("urn:btih:")), None)
    if not xt:
        return None, []
    raw = xt[9:]
    digest = bytes.fromhex(raw) if len(raw) == 40 else base64.b32decode(raw.upper())
    return digest, query.get("tr", [])


def torrent_identity(release):
    if release.get("magnetUrl"):
        return parse_magnet(release["magnetUrl"])
    if release.get("infoHash") and len(release["infoHash"]) == 40:
        return bytes.fromhex(release["infoHash"]), []
    url = release.get("downloadUrl")
    if not url:
        return None, []
    try:
        body = urllib.request.urlopen(url, timeout=20).read()
    except urllib.error.HTTPError as e:
        location = e.headers.get("Location", "")
        return parse_magnet(location) if location.startswith("magnet:") else (None, [])
    except Exception:
        return None, []
    if body[:1] != b"d":
        return None, []
    try:
        meta, _ = bdecode(body)
        start, end = meta[(b"info", "span")]
    except Exception:
        return None, []
    trackers = [t.decode(errors="ignore") for tier in meta.get(b"announce-list", []) for t in tier]
    if meta.get(b"announce"):
        trackers.append(meta[b"announce"].decode(errors="ignore"))
    return hashlib.sha1(body[start:end]).digest(), trackers


def udp_scrape(host, port, digests, timeout=3):
    found = {}
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(timeout)
    try:
        addr = (socket.gethostbyname(host), port)
        tid = random.getrandbits(32)
        sock.sendto(struct.pack(">QII", 0x41727101980, 0, tid), addr)
        data, _ = sock.recvfrom(2048)
        action, rtid, conn = struct.unpack(">IIQ", data[:16])
        if action != 0 or rtid != tid:
            return found
        for n in range(0, len(digests), BATCH):
            chunk = digests[n:n + BATCH]
            tid = random.getrandbits(32)
            sock.sendto(struct.pack(">QII", conn, 2, tid) + b"".join(chunk), addr)
            data, _ = sock.recvfrom(16384)
            action, rtid = struct.unpack(">II", data[:8])
            if action != 2 or rtid != tid:
                continue
            for k, digest in enumerate(chunk):
                off = 8 + 12 * k
                if len(data) >= off + 12:
                    seeders, _, leechers = struct.unpack(">III", data[off:off + 12])
                    found[digest] = (seeders, leechers)
    except Exception:
        pass
    finally:
        sock.close()
    return found


def http_scrape(announce, digest, timeout=6):
    if "/announce" not in announce:
        return None
    url = announce.replace("/announce", "/scrape", 1)
    url += ("&" if "?" in url else "?") + "info_hash=" + urllib.parse.quote(digest)
    try:
        meta, _ = bdecode(urllib.request.urlopen(url, timeout=timeout).read())
        stats = meta.get(b"files", {}).get(digest)
        return (stats.get(b"complete", 0), stats.get(b"incomplete", 0)) if stats else None
    except Exception:
        return None


def real_swarms(releases):
    with ThreadPoolExecutor(8) as pool:
        identities = list(pool.map(torrent_identity, releases))
    targets = set(TRACKERS)
    http_jobs = []
    for digest, trackers in identities:
        if not digest:
            continue
        for tracker in trackers:
            parsed = urllib.parse.urlparse(tracker)
            if parsed.scheme == "udp" and parsed.hostname and parsed.port:
                targets.add((parsed.hostname, parsed.port))
            elif parsed.scheme in ("http", "https"):
                http_jobs.append((tracker, digest))
    digests = list({d for d, _ in identities if d})
    best = {d: (0, 0) for d in digests}
    with ThreadPoolExecutor(16) as pool:
        for result in pool.map(lambda t: udp_scrape(t[0], t[1], digests), targets):
            for digest, stats in result.items():
                if stats[0] > best[digest][0]:
                    best[digest] = stats
        for (tracker, digest), stats in zip(http_jobs, pool.map(lambda j: http_scrape(*j), http_jobs)):
            if stats and stats[0] > best[digest][0]:
                best[digest] = stats
    return [{"hash": d.hex(), "seeders": best[d][0], "leechers": best[d][1]} if d else None for d, _ in identities]
