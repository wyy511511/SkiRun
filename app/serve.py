"""
Local server for the Super-G annotation player (app/index.html).

Serves the app/ folder with HTTP Range support (needed for <video> seeking) plus a small JSON API:
  GET  /api/annotations        start-time checks (analysis/data/sg_start_annotations.json)
  POST /api/annotations        {"bib": 12, "status": "ok|corrected|unseen|reset", "start": 1689.12, "pred": 1688.7}
  GET  /api/frame?bib=10&t=1500.12&w=240
                               one JPEG frame of a racer's clip at video time t (cached on disk)
  GET  /api/moments            hand-picked moments (analysis/data/sg_moments.json)
  POST /api/moments            {"bib": 6, "t": 1117.4, "label": "...", "by": "coach"}
                               -> saves the moment and finds the same place in every other run
  POST /api/moments            {"delete": "M3"}
Binds to 127.0.0.1 only.

Usage
  python3 -I app/serve.py [--port 8765] [--index /path/to/sg_index]
  (without --index it uses analysis/cache/sg_index when that folder exists; the index is only needed
   to find a hand-picked moment in the other runs)
"""
import datetime, json, os, re, shutil, subprocess, sys, threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

APP = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(APP)
DATA = os.path.join(ROOT, "analysis", "data")
ANN = os.path.join(DATA, "sg_start_annotations.json")
MOMENTS = os.path.join(DATA, "sg_moments.json")
LANDMARKS = os.path.join(DATA, "sg_landmarks.json")
THUMBS = os.path.join(ROOT, "analysis", "cache", "thumbs")
STATUSES = {"ok", "corrected", "unseen", "reset"}
WIDTHS = {160, 240, 320, 480}
FPS60 = 60000 / 1001
lock = threading.Lock()
ffmpeg_slots = threading.Semaphore(6)
FFMPEG = shutil.which("ffmpeg")
_state = {"index_dir": None, "ix": None, "mod": None, "runs": None}


def now():
    return datetime.datetime.now().isoformat(timespec="seconds")


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def load_ann():
    return load_json(ANN, {"note": "Manual start-time checks from app/index.html. status: ok = prediction confirmed, "
                                   "corrected = start set by hand (video seconds), unseen = start gate not visible.",
                           "starts": {}})


def load_moments():
    return load_json(MOMENTS, {"note": "Moments picked by hand in app/index.html (video seconds). hits = where the program "
                                       "found the same place in the other runs.", "moments": []})


def clips():
    """bib -> clip info from app/data/runs.js."""
    if _state["runs"] is None:
        s = open(os.path.join(APP, "data", "runs.js"), encoding="utf-8").read()
        d = json.loads(s[s.index("{"):].rstrip().rstrip(";"))
        _state["runs"] = {r["bib"]: r for r in d["runs"]}
    return _state["runs"]


def num(v, lo, hi):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not (lo <= float(v) <= hi):
        raise ValueError("bad number")
    return float(v)


def frame_jpeg(bib, t, w):
    """JPEG bytes of the clip frame shown at video time t."""
    r = clips().get(bib)
    if r is None or w not in WIDTHS or FFMPEG is None:
        raise ValueError("bad frame request")
    k = int((t - r["clip_start"]) * FPS60 + 1e-6)                 # clip frame index (as the player counts)
    if k < 1 or k > int(r["clip_dur"] * FPS60) - 2:
        raise ValueError("time outside the clip")
    os.makedirs(THUMBS, exist_ok=True)
    path = os.path.join(THUMBS, f"b{bib:02d}_{k}_{w}.jpg")
    if not os.path.exists(path):
        clip = os.path.join(APP, "clips", f"sg_bib{bib:02d}.mp4")
        if not os.path.exists(clip):
            raise ValueError("clip missing")
        cmd = [FFMPEG, "-nostdin", "-v", "error", "-ss", f"{(k - 0.5) / FPS60:.4f}", "-i", clip, "-frames:v", "1",
               "-vf", f"scale={w}:-2", "-q:v", "5", "-f", "image2pipe", "-vcodec", "mjpeg", "-"]
        with ffmpeg_slots:
            out = subprocess.run(cmd, capture_output=True, timeout=30).stdout
        if len(out) < 200:
            raise ValueError("no frame")
        tmp = path + f".{threading.get_ident()}.tmp"
        with open(tmp, "wb") as f:
            f.write(out)
        os.replace(tmp, path)
    with open(path, "rb") as f:
        return f.read()


def locate_moment(bib, t):
    if _state["index_dir"] is None:
        raise RuntimeError("no frame index: the moment is saved, but other runs cannot be searched")
    with lock:
        if _state["ix"] is None:
            sys.path.insert(0, os.path.join(ROOT, "analysis", "prototypes"))
            import sg_landmarks
            _state["mod"], _state["ix"] = sg_landmarks, sg_landmarks.FrameIndex(_state["index_dir"])
        L = _state["mod"]
        runs = L.load_runs(os.path.join(APP, "data", "runs.js"), ANN)
        lms = load_json(LANDMARKS, {"landmarks": []})["landmarks"]
        return L.locate_moment(_state["ix"], runs, lms, bib, t)


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=APP, **k)

    def log_message(self, fmt, *args):
        pass

    def send_json(self, code, obj):
        b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def end_headers(self):
        self.send_header("Accept-Ranges", "bytes")
        if not self.path.startswith(("/clips/", "/api/")):       # always serve the latest page, scripts and data
            self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/api/annotations":
            return self.send_json(200, load_ann())
        if u.path == "/api/moments":
            return self.send_json(200, load_moments())
        if u.path == "/api/frame":
            try:
                q = parse_qs(u.query)
                img = frame_jpeg(int(q["bib"][0]), float(q["t"][0]), int(q.get("w", ["240"])[0]))
            except (KeyError, ValueError, IndexError, subprocess.SubprocessError, OSError) as e:
                return self.send_json(404, {"error": str(e)})
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(img)))
            self.send_header("Cache-Control", "max-age=86400")
            self.end_headers()
            self.wfile.write(img)
            return
        path = self.translate_path(self.path)
        if os.path.isfile(path) and self.headers.get("Range"):
            return self.send_range(path)
        return super().do_GET()

    def send_range(self, path):
        size = os.path.getsize(path)
        m = re.match(r"bytes=(\d*)-(\d*)$", self.headers["Range"].strip())
        if not m or (m.group(1) == "" and m.group(2) == ""):
            self.send_response(416); self.send_header("Content-Range", f"bytes */{size}"); self.end_headers(); return
        if m.group(1) == "":
            a, b = max(0, size - int(m.group(2))), size - 1
        else:
            a = int(m.group(1)); b = min(int(m.group(2)) if m.group(2) else size - 1, size - 1)
        if a >= size or a > b:
            self.send_response(416); self.send_header("Content-Range", f"bytes */{size}"); self.end_headers(); return
        self.send_response(206)
        self.send_header("Content-Type", self.guess_type(path))
        self.send_header("Content-Range", f"bytes {a}-{b}/{size}")
        self.send_header("Content-Length", str(b - a + 1))
        self.end_headers()
        with open(path, "rb") as f:
            f.seek(a); left = b - a + 1
            try:
                while left > 0:
                    chunk = f.read(min(1 << 16, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk); left -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if n <= 0 or n > 20000:
                return self.send_json(413, {"error": "body size"})
            body = json.loads(self.rfile.read(n).decode("utf-8"))
            if self.path == "/api/annotations":
                bib = int(num(body["bib"], 1, 99)); status = body["status"]
                if status not in STATUSES:
                    raise ValueError("bad status")
                with lock:
                    data = load_ann()
                    if status == "reset":
                        data["starts"].pop(str(bib), None); rec = None
                    else:
                        rec = {"status": status, "pred": round(num(body.get("pred", 0), 0, 9000), 3),
                               "note": str(body.get("note", ""))[:200], "saved": now()}
                        if status == "corrected":
                            rec["start"] = round(num(body["start"], 0, 9000), 3)
                        data["starts"][str(bib)] = rec
                    data["updated"] = now()
                    save_json(ANN, data)
                return self.send_json(200, {"ok": True, "bib": bib, "record": rec})
            if self.path == "/api/moments":
                if "delete" in body:
                    with lock:
                        data = load_moments()
                        data["moments"] = [m for m in data["moments"] if m["id"] != str(body["delete"])]
                        data["updated"] = now(); save_json(MOMENTS, data)
                    return self.send_json(200, {"ok": True})
                bib = int(num(body["bib"], 1, 99)); t = round(num(body["t"], 0, 9000), 3)
                if bib not in clips():
                    raise ValueError("unknown bib")
                rec = {"label": str(body.get("label", "")).strip()[:60], "bib": bib, "t": t,
                       "by": str(body.get("by", "user"))[:20], "created": now()}
                try:
                    res = locate_moment(bib, t)
                    rec.update(m=res.get("m"), hits=res["hits"], ref_cut=bool(res.get("ref_cut")))
                except RuntimeError as e:
                    rec.update(m=None, hits={str(bib): {"t": t, "score": 1.0, "sharp": 1.0, "cls": "src"}}, note=str(e))
                with lock:
                    data = load_moments()
                    used = [int(m["id"][1:]) for m in data["moments"] if re.fullmatch(r"M\d+", m["id"])]
                    rec["id"] = f"M{max(used, default=0) + 1}"
                    data["moments"].append(rec); data["updated"] = now(); save_json(MOMENTS, data)
                return self.send_json(200, {"ok": True, "moment": rec})
            return self.send_json(404, {"error": "unknown endpoint"})
        except (KeyError, ValueError, TypeError) as e:
            return self.send_json(400, {"error": str(e)})


def main():
    port = int(sys.argv[sys.argv.index("--port") + 1]) if "--port" in sys.argv else 8765
    if "--index" in sys.argv:
        _state["index_dir"] = sys.argv[sys.argv.index("--index") + 1]
    elif os.path.isdir(os.path.join(ROOT, "analysis", "cache", "sg_index")):
        _state["index_dir"] = os.path.join(ROOT, "analysis", "cache", "sg_index")
    print("frame index:", _state["index_dir"] or "none (hand-picked moments will not be searched in other runs)", flush=True)
    print("ffmpeg:", FFMPEG or "NOT FOUND (thumbnails disabled)", flush=True)
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"Super-G player: http://127.0.0.1:{port}/   (Ctrl+C to stop)", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
