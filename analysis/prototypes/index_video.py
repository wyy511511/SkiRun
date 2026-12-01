"""
One decoding pass over a broadcast video (or a span of it) -> a small per-frame index used to
find every run and to align runs.

For each frame (29.97 fps; a source with another frame rate is resampled to that grid) it stores:
  PREFIX_g48.u8    27x48 grey thumbnail, uint8 (1,296 B/frame, ~330 MB for 2h22m)
  PREFIX_cut.f32   shot-change score (HSV-histogram + grey difference, same formula as shot_detect.py)
  PREFIX_rgb.f32   mean R, G, B (finds black frames, logo wipes, adverts)
  PREFIX_meta.json {"start": s, "fps": 29.97..., "n": frames, "h": 27, "w": 48}
Frame i is at video time start + i / fps (ffmpeg emits a constant frame rate for raw output).

Usage
  python3 -I index_video.py VIDEO OUT_PREFIX [--start S] [--dur D]
  (run several spans in parallel to use more cores; ~7-8x realtime per process on an M2)
"""
import json, subprocess, sys, time
import cv2
import numpy as np

W, H = 96, 54


def arg(name, default):
    return float(sys.argv[sys.argv.index(name) + 1]) if name in sys.argv else default


def source_rate(video):
    """Average frame rate of the first video stream (ffprobe), in frames per second."""
    out = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=avg_frame_rate,r_frame_rate", "-of", "json", video])
    st = json.loads(out)["streams"][0]

    def val(text):
        a, _, b = (text or "0/1").partition("/")
        return float(a) / float(b) if b and float(b) else float(a or 0)
    return val(st.get("avg_frame_rate")) or val(st.get("r_frame_rate"))


def main():
    video, out = sys.argv[1], sys.argv[2]
    start, dur = arg("--start", 0.0), arg("--dur", 0.0)
    fps = 30000 / 1001
    # Everything downstream counts frames at 29.97 per second. The two challenge videos are 29.97 (interlaced) and are
    # read as they are. Any other source (25, 30, 50, 60 fps: web copies, European feeds) is resampled to that grid first.
    # Without this a 30.00 fps file drifts by 0.1 %: 8.7 s over 2 h 25 min. (Found on the third video, 2026-11-30.)
    src = source_rate(video)
    vf = f"scale={W}:{H}:flags=area"
    if src and abs(src / fps - 1) > 1e-4:
        vf = "fps=30000/1001," + vf
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-ss", str(start)] + (["-t", str(dur)] if dur else []) + [
        "-i", video, "-map", "0:v:0", "-vf", vf, "-pix_fmt", "rgb24", "-f", "rawvideo", "-"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, bufsize=10 ** 7)
    fg, fc, fr = open(out + "_g48.u8", "wb"), open(out + "_cut.f32", "wb"), open(out + "_rgb.f32", "wb")
    fb, n, t0 = W * H * 3, 0, time.time()
    prev_h = prev_g = None
    while True:
        b = p.stdout.read(fb)
        if len(b) < fb:
            break
        f = np.frombuffer(b, np.uint8).reshape(H, W, 3)
        hsv = cv2.cvtColor(f, cv2.COLOR_RGB2HSV)
        h = cv2.calcHist([hsv], [0, 1, 2], None, [8, 4, 4], [0, 180, 0, 256, 0, 256]).flatten()
        h /= h.sum() + 1e-9
        g = f.astype(np.float32).mean(axis=2)
        s = 0.0 if prev_h is None else 0.5 * np.abs(h - prev_h).sum() + np.abs(g - prev_g).mean() / 64
        prev_h, prev_g = h, g
        fg.write(cv2.resize(g, (48, 27), interpolation=cv2.INTER_AREA).round().astype(np.uint8).tobytes())
        fc.write(np.float32(s).tobytes())
        fr.write(f.reshape(-1, 3).mean(axis=0).astype(np.float32).tobytes())
        n += 1
        if n % (int(fps) * 600) == 0:
            print(f"{start + n / fps:8.1f}s video  {n / fps / (time.time() - t0):.1f}x realtime", flush=True)
    p.wait()
    for fh in (fg, fc, fr):
        fh.close()
    json.dump({"start": start, "fps": fps, "n": n, "h": 27, "w": 48, "source_fps": round(src, 5)}, open(out + "_meta.json", "w"))
    print(f"done: {n} frames ({n / fps:.1f}s) in {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
