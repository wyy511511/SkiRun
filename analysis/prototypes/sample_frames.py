"""
Grab one small thumbnail every N seconds from a long race video (fast keyframe seeks, parallel).

Usage
  python3 sample_frames.py VIDEO OUT_DIR [--every 60] [--start 0] [--end <duration>] [--width 384]

Output files are named t_<seconds>.jpg so contact_sheet.py can label them.
A 2h22m video at --every 60 takes ~1 minute on an M2.
"""
import argparse, json, os, subprocess
from concurrent.futures import ThreadPoolExecutor


def duration(video):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", video],
                         capture_output=True, text=True, check=True).stdout
    return float(json.loads(out)["format"]["duration"])


def grab(video, t, out_dir, width):
    out = os.path.join(out_dir, f"t_{t:g}.jpg")
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", str(t), "-i", video, "-frames:v", "1",
                    "-vf", f"scale={width}:-2", "-q:v", "4", out], check=True)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video"); ap.add_argument("out_dir")
    ap.add_argument("--every", type=float, default=60); ap.add_argument("--start", type=float, default=0)
    ap.add_argument("--end", type=float); ap.add_argument("--width", type=int, default=384)
    a = ap.parse_args()
    os.makedirs(a.out_dir, exist_ok=True)
    end = a.end if a.end is not None else duration(a.video) - 1
    times, t = [], a.start
    while t <= end:
        times.append(round(t, 3)); t += a.every
    with ThreadPoolExecutor(max_workers=8) as ex:
        list(ex.map(lambda tt: grab(a.video, tt, a.out_dir, a.width), times))
    print(f"wrote {len(times)} thumbnails to {a.out_dir}")


if __name__ == "__main__":
    main()
