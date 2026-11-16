"""
Local server for the Super-G start checker / comparison player (app/index.html).

Serves the app/ folder with HTTP Range support (needed for <video> seeking) plus a small JSON API:
  GET  /api/annotations   -> contents of analysis/data/sg_start_annotations.json
  POST /api/annotations   {"bib": 12, "status": "ok|corrected|unseen|reset", "start": 1689.12, "pred": 1688.7, "note": ""}
  POST /api/realign       {"bib": 12, "start": 1689.12, "ref_start": 1059.45, "official": null}
                          -> new gap curve vs the champion (needs the frame index from index_video.py)
Binds to 127.0.0.1 only.

Usage
  python3 -I app/serve.py [--port 8765] [--index /path/to/sg_index]
  (without --index it uses analysis/cache/sg_index when that folder exists)
"""
import datetime, json, os, re, sys, threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

APP = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(APP)
ANN = os.path.join(ROOT, "analysis", "data", "sg_start_annotations.json")
STATUSES = {"ok", "corrected", "unseen", "reset"}
REF_TIME = 66.77                       # champion's official time (bib 6)
lock = threading.Lock()
_index = {"dir": None, "ix": None, "mod": None}


def load_ann():
    try:
        with open(ANN, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"note": "Manual start-time checks from app/index.html. status: ok = prediction confirmed, "
                        "corrected = start set by hand (video seconds), unseen = start gate not visible.",
                "starts": {}}


def num(v, lo, hi):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not (lo <= float(v) <= hi):
        raise ValueError("bad number")
    return float(v)


def realign(body):
    if _index["dir"] is None:
        raise RuntimeError("no --index given")
    with lock:
        if _index["ix"] is None:
            sys.path.insert(0, os.path.join(ROOT, "analysis", "prototypes"))
            import sg_align
            _index["mod"], _index["ix"] = sg_align, sg_align.Index(_index["dir"])
        A = _index["mod"]
        start = num(body["start"], 0, 9000); ref = num(body["ref_start"], 0, 9000)
        off = body.get("official")
        off = None if off is None else num(off, 30, 200)
        a = A.align_run2(_index["ix"], ref, REF_TIME, start, off)
    w, g, t = a["weight"], a["gap_smooth"], a["t_ref"]
    ok = [t[i] for i in range(len(w)) if w[i] > 0.2]
    return {"dt": round(t[2] - t[0], 4), "gap": [round(v, 3) for v in g[::2]], "w": [round(min(v, 1.0), 2) for v in w[::2]],
            "pinned": off is not None, "end_gap": round(g[-1], 3), "trusted_pct": round(a["trusted_pct"], 1),
            "last_ok": round(ok[-1], 1) if ok else 0.0, "basis": {"x": start, "c": ref}}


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
        super().end_headers()

    def do_GET(self):
        if self.path.split("?")[0] == "/api/annotations":
            return self.send_json(200, load_ann())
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
                               "note": str(body.get("note", ""))[:200],
                               "saved": datetime.datetime.now().isoformat(timespec="seconds")}
                        if status == "corrected":
                            rec["start"] = round(num(body["start"], 0, 9000), 3)
                        data["starts"][str(bib)] = rec
                    data["updated"] = datetime.datetime.now().isoformat(timespec="seconds")
                    tmp = ANN + ".tmp"
                    with open(tmp, "w", encoding="utf-8") as f:
                        json.dump(data, f, ensure_ascii=False, indent=1)
                    os.replace(tmp, ANN)
                return self.send_json(200, {"ok": True, "bib": bib, "record": rec})
            if self.path == "/api/realign":
                return self.send_json(200, realign(body))
            return self.send_json(404, {"error": "unknown endpoint"})
        except (KeyError, ValueError, TypeError) as e:
            return self.send_json(400, {"error": str(e)})
        except RuntimeError as e:
            return self.send_json(503, {"error": str(e)})


def main():
    port = int(sys.argv[sys.argv.index("--port") + 1]) if "--port" in sys.argv else 8765
    if "--index" in sys.argv:
        _index["dir"] = sys.argv[sys.argv.index("--index") + 1]
    elif os.path.isdir(os.path.join(ROOT, "analysis", "cache", "sg_index")):
        _index["dir"] = os.path.join(ROOT, "analysis", "cache", "sg_index")
    print("frame index for re-alignment:", _index["dir"] or "none (re-alignment disabled)", flush=True)
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"Super-G player: http://127.0.0.1:{port}/   (Ctrl+C to stop)", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
