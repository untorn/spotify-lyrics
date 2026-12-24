"""Karaoke lyrics window for Spotify on Windows. Run it, or double-click "Start Lyrics.bat"."""
import base64, ctypes, json, os, subprocess, threading, time, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from sources import fetch

HERE = os.path.dirname(os.path.abspath(__file__))
PAGES = {"/": ("index.html", "text/html; charset=utf-8"), "/style.css": ("style.css", "text/css; charset=utf-8"),
         "/app.js": ("app.js", "text/javascript; charset=utf-8"), "/background.js": ("background.js", "text/javascript; charset=utf-8")}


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
        with open(os.path.join(HERE, "watch.ps1"), encoding="utf-8") as f:
            script = base64.b64encode(f.read().encode("utf-16-le")).decode()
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
                elif self.path in PAGES:
                    name, kind = PAGES[self.path]
                    with open(os.path.join(HERE, "web", name), "rb") as f:
                        body = f.read()
                else:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-cache")  # so an update shows up on the next start
                self.end_headers()
                self.wfile.write(body)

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


if __name__ == "__main__":
    App().run()
