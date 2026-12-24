"""Finds time-synced lyrics for a song by asking several free services at once."""
import base64, difflib, json, re, statistics, sys, urllib.parse, urllib.request, zlib
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed

# A line is (start, end, words); a word is (start, duration, text). Seconds. duration 0 = no word timing.


def seconds(stamp):
    total = 0.0
    for part in stamp.rstrip("s").split(":"):
        total = total * 60 + float(part)
    return total


def parse_ttml(text):
    lines = []
    for p in ET.fromstring(text).iter("{http://www.w3.org/ns/ttml}p"):
        words = []
        for el in p.iter():
            if el is not p and el.get("begin") and len(el) == 0:
                start = seconds(el.get("begin"))
                space = " " if (el.tail or "").startswith((" ", "\n")) else ""
                words.append((start, seconds(el.get("end")) - start, (el.text or "") + space))
        if not words and p.get("begin"):
            words = [(seconds(p.get("begin")), 0, "".join(p.itertext()).strip())]
        if words:
            lines.append((words[0][0], seconds(p.get("end")) if p.get("end") else words[-1][0] + words[-1][1], words))
    return lines


def parse_yrc(text):
    lines = []
    for raw in text.splitlines():
        head = re.match(r"\[(\d+),(\d+)\]", raw)
        if not head:
            continue
        words = [(int(a) / 1000, int(b) / 1000, t)
                 for a, b, t in re.findall(r"\((\d+),(\d+),\d+\)(.*?)(?=\(\d+,\d+,\d+\)|$)", raw)]
        if words:
            start = int(head[1]) / 1000
            lines.append((start, start + int(head[2]) / 1000, words))
    return lines


def parse_krc(text):
    lines = []
    for raw in text.splitlines():
        head = re.match(r"\[(\d+),(\d+)\]", raw)
        if not head:
            continue
        start = int(head[1]) / 1000
        words = [(start + int(a) / 1000, int(b) / 1000, t)
                 for a, b, t in re.findall(r"<(\d+),(\d+),\d+>([^<]*)", raw)]
        if words:
            lines.append((start, start + int(head[2]) / 1000, words))
    return lines


def estimate(lines):
    """Guess word timing for line-timed lyrics, by word length."""
    out = []
    for start, end, words in lines:
        text = words[0][2]
        # shortcut: assumes ~0.09 s of singing per character; only a real word-timed source is exact
        sung = min((end - start) * 0.85, 0.09 * len(text) + 0.3)
        at, parts = start, []
        for word in re.findall(r"\S+\s*", text):
            dur = sung * len(word) / len(text)
            parts.append((at, dur, word))
            at += dur
        out.append((start, end, parts or words))
    return out


def parse_lrc(text):
    rows = [(int(m[1]) * 60 + float(m[2]), m[3].strip())
            for m in (re.match(r"\[(\d+):([\d.]+)\](.*)", r) for r in text.splitlines()) if m]
    ends = [r[0] for r in rows[1:]] + [rows[-1][0] + 8] if rows else []
    return [(s, e, [(s, 0, t or "♪")]) for (s, t), e in zip(rows, ends)]


def get_json(url, params):
    req = urllib.request.Request(url + "?" + urllib.parse.urlencode(params),
                                 headers={"User-Agent": "Mozilla/5.0", "Referer": "https://music.163.com"})
    with urllib.request.urlopen(req, timeout=7) as r:
        return json.load(r)


def matches(hits, title, artist, duration, read):
    """Search hits for this song, best first. read(hit) -> (name, artists, seconds).

    An exact title beats a remix, then the closest length. A length up to 8 s off
    still counts when the artist agrees, since services list different releases."""
    title, artist = title.split(" - ")[0].lower(), artist.split(",")[0].lower()
    scored = []
    for hit in hits:
        name, by, length = read(hit)
        off = abs(length - duration)
        if title in name.lower() and (off <= 3 or off <= 8 and artist in by.lower()):
            scored.append(((name.lower() != title, off), hit))
    return [hit for _, hit in sorted(scored, key=lambda x: x[0])]


def unison(title, artist, duration):
    data = get_json("https://unison.betterlyrics.org/lyrics",
                    {"song": title, "artist": artist, "duration": int(duration)})["data"]
    parser = {"ttml": parse_ttml, "lrc": parse_lrc}.get(data.get("format"))
    return parser(data["lyrics"]) if parser else []


def netease(title, artist, duration):
    found = get_json("https://music.163.com/api/cloudsearch/pc",
                     {"s": f"{title} {artist}", "type": 1, "limit": 10})["result"].get("songs", [])
    read = lambda x: (x["name"], ", ".join(a["name"] for a in x.get("ar", [])), x["dt"] / 1000)
    for song in matches(found, title, artist, duration, read)[:3]:  # a match may have no word timing
        data = get_json("https://music.163.com/api/song/lyric/v1", {"id": song["id"], "yv": 0, "lv": 0})
        lines = parse_yrc(data.get("yrc", {}).get("lyric", ""))
        if lines:
            return lines
    return []


def kugou(title, artist, duration):
    found = get_json("https://krcs.kugou.com/search", {"ver": 1, "man": "yes", "client": "mobi",
                     "keyword": f"{artist} - {title}"}).get("candidates", [])
    for hit in matches(found, title, artist, duration,
                       lambda x: (x["song"], x["singer"], x["duration"] / 1000))[:1]:
            data = get_json("https://lyrics.kugou.com/download", {"ver": 1, "client": "pc", "id": hit["id"],
                            "accesskey": hit["accesskey"], "fmt": "krc", "charset": "utf8"})
            key = b"@Gaw^2tGQ61-\xce\xd2ni"  # KuGou's fixed scrambling key for .krc files
            raw = base64.b64decode(data["content"])[4:]
            return parse_krc(zlib.decompress(bytes(b ^ key[i % 16] for i, b in enumerate(raw))).decode("utf-8-sig"))
    return []


def lrclib(title, artist, duration):
    hits = get_json("https://lrclib.net/api/search", {"track_name": title, "artist_name": artist})
    synced = [x for x in hits if x.get("syncedLyrics")]
    for hit in matches(synced, title, artist, duration,
                       lambda x: (x["trackName"], x["artistName"], x.get("duration") or 0))[:1]:
            return parse_lrc(hit["syncedLyrics"])
    return []


def clean(title):
    """Drop "(feat. X)" and "- 2011 Remaster" tails that other services don't use."""
    return re.sub(r"\s*[(\[](feat|ft|with)\b[^)\]]*[)\]]|\s+-\s+[^-]*(remaster|version|edit)[^-]*$", "", title, flags=re.I)


def drift(base, other):
    """How many seconds later `other` times the same lines than `base`, or None if unclear."""
    def text(line):
        return re.sub(r"\W", "", "".join(w[2] for w in line[2]).lower())

    diffs = []
    for line in base:
        near = [o[0] - line[0] for o in other
                if abs(o[0] - line[0]) < 4 and difflib.SequenceMatcher(None, text(line), text(o)).ratio() > .6]
        if near:
            diffs.append(min(near, key=abs))
    return statistics.median(diffs) if len(diffs) >= 5 else None


def combine(found):
    """Pick the best lyrics from the sources that have answered, and correct their timing."""
    for name in ("unison", "netease", "kugou"):
        if found.get(name):
            lines = found[name]
            others = [drift(lines, o) for n, o in found.items() if n != name and o]
            # services disagree by up to 0.6 s: move to the middle of all of them
            shift = statistics.median([0] + [d for d in others if d is not None])
            return [(s + shift, e + shift, [(at + shift, d, t) for at, d, t in words]) for s, e, words in lines], name
    if found.get("lrclib"):
        return estimate(found["lrclib"]), "lrclib, word timing estimated"
    return [], "none"


def fetch(title, artist, duration, publish=lambda lines, source: None):
    """Ask every source at once; publish the best so far each time one answers."""
    title, found = clean(title), {}
    if not artist:  # ads and some podcasts: nothing to look up, and unison answers 400
        return [], "none"
    with ThreadPoolExecutor(4) as pool:
        jobs = {pool.submit(f, title, artist, duration): f.__name__ for f in (unison, netease, kugou, lrclib)}
        for job in as_completed(jobs):
            try:
                found[jobs[job]] = job.result()
            except Exception as e:  # a missing song or a dead service
                if getattr(e, "code", None) != 404:  # 404 only means "don't have that song"
                    print(f"{jobs[job]}: {e}", file=sys.stderr)
                continue
            lines, source = combine(found)
            if lines:
                publish(lines, source)
    return combine(found)
