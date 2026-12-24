"""Karaoke lyrics window for Spotify on Windows (display: page.html). Run with --selftest to check the lyrics parsers."""
import array, base64, ctypes, difflib, json, os, re, statistics, struct, subprocess, sys, threading, time, urllib.parse, urllib.request, uuid, webbrowser, zlib
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# ---------------------------------------------------------------- what Spotify is playing
# Windows' own media controls, read through PowerShell so nothing has to be installed.
# Prints JSON four times a second; a number written to its input jumps to that second of the song.
WATCH = r"""
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$mgrType = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager,Windows.Media.Control,ContentType=WindowsRuntime]
$propType = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties,Windows.Media.Control,ContentType=WindowsRuntime]
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
function Wait-Op($op, $type) { $t = $asTask.MakeGenericMethod($type).Invoke($null, @($op)); $t.Wait() | Out-Null; $t.Result }
$mgr = Wait-Op ($mgrType::RequestAsync()) $mgrType
$last = $null; $send = 0; $sent = $null
$stdin = New-Object IO.StreamReader([Console]::OpenStandardInput())
$read = $stdin.ReadLineAsync()
# PowerShell 5.1 can't pick this overload for a WinRT object by itself
$input_ = [Windows.Storage.Streams.IInputStream,Windows.Storage.Streams,ContentType=WindowsRuntime]
$asStream = [System.IO.WindowsRuntimeStreamExtensions].GetMethod('AsStreamForRead', [Type[]]@($input_))
while ($true) {
  $out = @{}
  try {
    $s = $mgr.GetSessions() | Where-Object { $_.SourceAppUserModelId -like '*Spotify*' } | Select-Object -First 1
    if ($s) {
      $m = Wait-Op ($s.TryGetMediaPropertiesAsync()) $propType
      $art = $null
      # the cover can lag behind the title, so keep checking for a while and send it when it changes
      $key = "$($m.Title)|$($m.Artist)|$($m.AlbumTitle)"
      if ($key -ne $last) { $last = $key; $send = 24 }
      if ($send -gt 0 -and $m.Thumbnail) {
        $send--
        $stream = Wait-Op ($m.Thumbnail.OpenReadAsync()) ([Windows.Storage.Streams.IRandomAccessStreamWithContentType,Windows.Storage.Streams,ContentType=WindowsRuntime])
        $bytes = New-Object IO.MemoryStream
        $asStream.Invoke($null, @($stream)).CopyTo($bytes)
        $read_ = [Convert]::ToBase64String($bytes.ToArray())
        if ($read_ -ne $sent) { $sent = $read_; $art = $read_ }
      }
      $t = $s.GetTimelineProperties()
      $playing = "$($s.GetPlaybackInfo().PlaybackStatus)" -eq 'Playing'
      $pos = $t.Position.TotalSeconds
      if ($playing) { $pos += ([DateTimeOffset]::Now - $t.LastUpdatedTime).TotalSeconds }
      $out = @{ title = $m.Title; artist = $m.Artist; album = $m.AlbumTitle; duration = $t.EndTime.TotalSeconds; position = $pos; playing = $playing }
      if ($art) { $out.art = $art }
    }
  } catch {}
  [Console]::WriteLine((ConvertTo-Json $out -Compress))
  if ($read.Wait(250)) {
    if ($null -eq $read.Result) { break }
    try {
      $ticks = [long]([double]::Parse($read.Result, [Globalization.CultureInfo]::InvariantCulture) * 1e7)
      if ($s) { $null = Wait-Op ($s.TryChangePlaybackPositionAsync($ticks)) ([bool]) }
    } catch {}
    $read = $stdin.ReadLineAsync()
  }
}
"""

# ---------------------------------------------------------------- finding lyrics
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


# ---------------------------------------------------------------- the sound, for the Visualizer style


def com(obj, index, *args):
    """Call method number `index` of a Windows COM object. Raises OSError if Windows reports a failure."""
    table = ctypes.cast(ctypes.cast(obj, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.POINTER(ctypes.c_void_p))
    return ctypes.CFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p)(table[index])(obj, *args)


def sound():
    """Yield what the PC is playing right now as 24 kHz mono float samples. Ends after 3 s of silence.

    Listens to the output that is loudest at the start, so asking again finds the music if it moved."""
    guid, ref, new = lambda text: uuid.UUID(text).bytes_le, ctypes.byref, ctypes.c_void_p
    ole = ctypes.OleDLL("ole32")
    ole.CoInitializeEx(None, 0)
    finder, outputs, device, client, reader = new(), new(), new(), new(), new()
    count, level, data, frames, flags = ctypes.c_uint(), ctypes.c_float(), new(), ctypes.c_uint(), ctypes.c_uint()
    ole.CoCreateInstance(guid("BCDE0395-E52F-467C-8E3D-C4579291692E"), None, 23, guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), ref(finder))
    com(finder, 4, 0, 0, ref(device))  # the default output, unless another one is louder
    com(finder, 3, 0, 1, ref(outputs))
    com(outputs, 3, ref(count))
    loudest = 0
    for n in range(count.value):
        other, meter = new(), new()
        com(outputs, 4, n, ref(other))
        com(other, 3, guid("C02216F6-8C67-4B5B-9D00-D008E73E0064"), 23, None, ref(meter))
        com(meter, 3, ref(level))
        com(meter, 2)
        if level.value > loudest:
            loudest, device, other = level.value, other, device
        com(other, 2)
    com(device, 3, guid("1CB9AD4C-DBFA-4C32-B178-C2F568A703B2"), 23, None, ref(client))
    # shared mode, loopback, and let Windows convert to our format
    com(client, 3, 0, ctypes.c_uint(0x88020000), ctypes.c_longlong(2000000), ctypes.c_longlong(0),
        struct.pack("<HHIIHHH", 3, 1, 24000, 96000, 4, 32, 0), None)
    com(client, 14, guid("C8ADBD64-E71E-48A0-A4DE-185C395CD317"), ref(reader))
    com(client, 10)
    heard = sent = time.monotonic()
    try:
        while time.monotonic() - heard < 3:
            chunk = b""
            com(reader, 5, ref(frames))
            while frames.value:
                com(reader, 3, ref(data), ref(frames), ref(flags), None, None)
                chunk += bytes(frames.value * 4) if flags.value & 2 else ctypes.string_at(data, frames.value * 4)
                com(reader, 4, frames.value)
                com(reader, 5, ref(frames))
            if max(map(abs, array.array("f", chunk)), default=0) > 5e-5:  # headphones can hiss a little when nothing plays
                heard = time.monotonic()
            if chunk or time.monotonic() - sent > .25:  # Windows sends nothing at all while nothing plays
                sent = time.monotonic()
                yield chunk or bytes(960)
            time.sleep(.008)
    finally:
        com(client, 11)
        for thing in (reader, client, device, outputs, finder):
            com(thing, 2)
        ole.CoUninitialize()


# ---------------------------------------------------------------- the window


def pin(on):
    """Keep our window above the others (or stop). False if the window wasn't found."""
    user32 = ctypes.windll.user32
    user32.FindWindowW.restype = ctypes.c_void_p
    user32.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p] + [ctypes.c_int] * 4 + [ctypes.c_uint]
    window = user32.FindWindowW("Chrome_WidgetWin_1", "Lyrics")  # the Edge app window carries the page title
    # -1 topmost, -2 normal; 0x13 keeps position, size and focus
    return bool(window) and bool(user32.SetWindowPos(window, ctypes.c_void_p(-1 if on else -2), 0, 0, 0, 0, 0x13))


class App:
    def __init__(self):
        self.state, self.got, self.track, self.lines, self.source, self.art = {}, 0.0, None, [], "", ""
        self.cache, self.rev = {}, 0
        script = base64.b64encode(WATCH.encode("utf-16-le")).decode()
        self.proc = subprocess.Popen(["powershell", "-NoProfile", "-EncodedCommand", script], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
                                     creationflags=subprocess.CREATE_NO_WINDOW)
        threading.Thread(target=self.watch, daemon=True).start()

    def seek(self, seconds):
        if 0 <= seconds <= self.state.get("duration", 0):  # also rejects nan
            self.proc.stdin.write(f"{seconds:.3f}\n")
            self.proc.stdin.flush()

    def watch(self):
        for row in self.proc.stdout:
            try:
                state = json.loads(row)
            except ValueError:
                continue
            self.art = state.pop("art", self.art)
            self.state, self.got = state, time.monotonic()
            # Spotify can report the old length for a moment after a new title, so the length is part of the key
            track = (state.get("title"), state.get("artist"), round(state.get("duration") or 0))
            if track[0] and track[2] and track != self.track:
                self.track = track
                if track in self.cache:
                    self.show(track, *self.cache[track])
                else:
                    self.show(track, [], "searching...")
                    threading.Thread(target=self.load, args=(track,), daemon=True).start()

    def show(self, track, lines, source):
        if track == self.track and (lines, source) != (self.lines, self.source):  # the song may have changed
            self.lines, self.source, self.rev = lines, source, self.rev + 1

    def load(self, track):
        lines, source = fetch(*track, publish=lambda *found: self.show(track, *found))
        if lines:
            self.cache[track] = lines, source
        self.show(track, lines, source if lines else "No synced lyrics for this song")

    def snapshot(self):
        s = dict(self.state)
        if s.get("playing"):
            s["position"] += time.monotonic() - self.got
        return {**s, "lines": self.lines, "source": self.source, "rev": self.rev, "art": self.art}

    def serve(self):
        app, seen = self, [None]

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                seen[0] = time.monotonic()
                if self.path == "/state":
                    body, kind = json.dumps(app.snapshot()).encode(), "application/json"
                elif self.path == "/":
                    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "page.html"), "rb") as f:
                        body, kind = f.read(), "text/html; charset=utf-8"
                elif self.path == "/sound":
                    return self.stream_sound()
                else:
                    return self.send_error(404)
                self.send_response(200)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-cache")  # so an update shows up on the next start
                self.end_headers()
                self.wfile.write(body)

            def stream_sound(self):
                # this is everything the PC plays, so only our own page may have it: other websites can't send
                # the custom header, and the host check stops ones that point their own name at this computer
                if not self.headers.get("X-Lyrics") or self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
                    return self.send_error(403)
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.end_headers()
                try:
                    for chunk in sound():
                        self.wfile.write(chunk)
                except OSError:  # the window closed or the headphones were unplugged; the page asks again if it needs to
                    pass

            def do_POST(self):
                key = {"/prev": 0xB1, "/toggle": 0xB3, "/next": 0xB0}.get(self.path)  # media keys
                # the custom header stops other websites from pressing these: browsers preflight it
                if key and self.headers.get("X-Lyrics"):
                    ctypes.windll.user32.keybd_event(key, 0, 0, 0)
                    ctypes.windll.user32.keybd_event(key, 0, 2, 0)
                if self.path.startswith("/seek/") and self.headers.get("X-Lyrics"):
                    try:
                        app.seek(float(self.path[6:]))
                    except ValueError:
                        pass
                status = 204
                if self.path in ("/pin", "/unpin") and self.headers.get("X-Lyrics") and not pin(self.path == "/pin"):
                    status = 404
                self.send_response(status)
                self.end_headers()

            def log_message(self, *args):
                pass

        try:
            ThreadingHTTPServer.allow_reuse_address = False
            server = ThreadingHTTPServer(("127.0.0.1", 47813), Handler)
        except OSError:
            server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)

        def quit_when_window_closes():
            while not seen[0] or time.monotonic() - seen[0] < 150:  # minimized windows poll only once a minute
                time.sleep(2)
            server.shutdown()

        threading.Thread(target=quit_when_window_closes, daemon=True).start()
        return server

    def run(self):
        server = self.serve()
        url = f"http://127.0.0.1:{server.server_port}/"
        edge = os.path.join(os.environ.get("ProgramFiles(x86)", ""), "Microsoft", "Edge", "Application", "msedge.exe")
        if os.path.exists(edge):
            subprocess.Popen([edge, f"--app={url}", "--window-size=1180,760"])
        else:
            webbrowser.open(url)
        print(url, flush=True)
        try:
            server.serve_forever()
        finally:
            self.proc.kill()


def selftest():
    ttml = ('<tt xmlns="http://www.w3.org/ns/ttml"><body><p begin="0:27.000" end="0:29.000">'
            '<span begin="0:27.000" end="0:27.500">I</span> <span begin="0:27.500" end="0:28.000">e</span>'
            '<span begin="0:28.000" end="0:29.000">nough</span></p></body></tt>')
    assert parse_ttml(ttml) == [(27.0, 29.0, [(27.0, 0.5, "I "), (27.5, 0.5, "e"), (28.0, 1.0, "nough")])]
    assert parse_yrc('{"t":0}\n[1000,900](1000,400,0)Hi (1400,500,0)(oh)') == [
        (1.0, 1.9, [(1.0, 0.4, "Hi "), (1.4, 0.5, "(oh)")])]
    assert parse_lrc("[00:01.50] a\n[00:03.00] b")[0] == (1.5, 3.0, [(1.5, 0, "a")])
    assert parse_lrc("") == []
    assert parse_krc("[ti:x]\n[1000,900]<0,400,0>Hi <400,500,0>yo") == [(1.0, 1.9, [(1.0, 0.4, "Hi "), (1.4, 0.5, "yo")])]
    words = estimate(parse_lrc("[00:01.00] ab cd\n[00:09.00] x"))[0][2]
    assert [w[2] for w in words] == ["ab ", "cd"] and words[0][0] == 1.0 and words[1][0] > 1.0
    assert clean("Raindance (feat. Tems)") == "Raindance" and clean("Song - 2011 Remaster") == "Song"
    hits = [("Song (Remix)", "A", 100), ("Song", "A", 106), ("Song", "B", 106)]
    assert matches(hits, "Song", "A", 100, lambda h: h) == [hits[1], hits[0]]
    early = [(n * 3.0, n * 3 + 2.0, [(n * 3.0, 1, f"line number {n}")]) for n in range(6)]
    late = [(s + .4, e + .4, [(s + .4, 1, w[0][2])]) for s, e, w in early]
    assert round(drift(early, late), 2) == .4
    lines, source = combine({"netease": late, "lrclib": early, "kugou": early})
    assert source == "netease" and round(lines[1][0], 2) == 3.0
    assert fetch("Advertisement", "", 30) == ([], "none")
    print("selftest ok")


if __name__ == "__main__":
    selftest() if "--selftest" in sys.argv else App().run()
