"""
Read the on-screen race clock of a "dirty feed" broadcast at every keyframe (about one per second).

This is a scoring tool. It is NOT part of the automatic pipeline and its output never feeds back into it:
the pipeline's result is frozen first, and this reads the answer that the broadcast graphics show.
Only the clock box is cropped (by ffmpeg) and passed to tesseract; no person or model looks at a frame.
The crop position, the threshold and the text parsing are those of analysis/prototypes/ocr_dh_graphics.py.

Usage
  python3 -I clock_scan.py VIDEO OUT_CSV [--parts 4] [--from S] [--to S] [--every S]
Output CSV: pts_s (time of the picture in the video), raw (text read in the clock box)

Without --every only keyframes are read: about one per second in the challenge videos, and no other frame has to be
decoded. A web copy has a keyframe only every 4 to 7 s (third video, 2026-11-30), which is too sparse to catch the
clock at the start and at the timing points. --every 0.5 decodes everything and reads one picture every half second.
The frame rate is taken from the file; it used to be fixed at 29.97.
"""
import csv, os, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "prototypes"))
import ocr_dh_graphics as O


def duration(video):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", video], capture_output=True, text=True)
    return float(r.stdout.strip())


def source_rate(video):
    """Average frame rate of the first video stream, frames per second."""
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=avg_frame_rate", "-of", "csv=p=0", video], capture_output=True, text=True)
    a, _, b = r.stdout.strip().partition("/")
    return float(a) / float(b) if b and float(b) else float(a)


def scan_part(video, a, b, pool, tmp, every=0.0, tag=""):
    """Keyframes between a and b: the clock box of each one is written as tmp/<frame number>.png, then read.
    With `every`: one picture every `every` seconds instead, written as tmp/<tag>_<index>.png (picture i is at a + i * every)."""
    x0, y0, x1, y1 = O.CLOCK_BOX
    w, h = x1 - x0, y1 - y0
    if every:
        cmd = ["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{a:.3f}", "-to", f"{b:.3f}", "-i", video, "-an",
               "-vf", f"fps={1 / every:.6f}:start_time=0,crop={w}:{h}:{x0}:{y0}", "-pix_fmt", "bgr24", "-start_number", "0", "-f", "image2", os.path.join(tmp, f"{tag}_%07d.png")]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(r.stderr[-400:])
        return
    # -frame_pts names every picture by its frame number in the whole file (with -copyts), so no timestamps have to be paired up
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-skip_frame", "nokey", "-ss", f"{a:.3f}", "-to", f"{b:.3f}", "-copyts", "-i", video, "-an",
           "-vf", f"crop={w}:{h}:{x0}:{y0}", "-fps_mode", "passthrough", "-pix_fmt", "bgr24", "-frame_pts", "1", "-f", "image2", os.path.join(tmp, "%08d.png")]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-400:])


def read_one(path):
    import cv2
    img = cv2.imread(path)
    return O.tess(O.prep(img)) if img is not None else ""


def main():
    video, out = sys.argv[1], sys.argv[2]
    opt = lambda k, d: float(sys.argv[sys.argv.index(k) + 1]) if k in sys.argv else d
    t0, t1, parts, every = opt("--from", 0.0), opt("--to", duration(video) + 1), int(opt("--parts", 4)), opt("--every", 0.0)
    edges = np.linspace(t0, t1, parts + 1)
    began = time.time()
    import tempfile
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(8) as pool, ThreadPoolExecutor(parts) as outer:
        list(outer.map(lambda k: scan_part(video, float(edges[k]), float(edges[k + 1]), pool, tmp, every, f"p{k:02d}"), range(parts)))
        names = sorted(f for f in os.listdir(tmp) if f.endswith(".png"))
        texts = list(pool.map(lambda f: read_one(os.path.join(tmp, f)), names))
    fps = source_rate(video)                           # frame numbers count in the file's own frame rate
    when = (lambda f: float(edges[int(f[1:3])]) + int(f[4:-4]) * every) if every else (lambda f: int(f[:-4]) / fps)
    rows = sorted((when(f), s) for f, s in zip(names, texts) if t0 <= when(f) < t1)
    with open(out, "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(["pts_s", "raw"])
        for t, s in rows:
            w.writerow([f"{t:.6f}", s])
    read = sum(1 for _, s in rows if O.parse_clock(s) is not None)
    print(f"{len(rows)} keyframes from {t0:.0f} to {t1:.0f} s, clock value read in {read}; {time.time() - began:.0f} s -> {out}")


if __name__ == "__main__":
    main()
