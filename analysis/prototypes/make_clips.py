"""
Cut browser-friendly per-run clips from a broadcast video.

Each clip: deinterlaced to 59.94 frames/s (bwdif, one frame per field, so the start-gate moment can be
checked to 1/60 s), 1280x720 H.264 yuv420p, 0.5 s keyframe interval (fast scrubbing), AAC audio,
moov atom at the front (+faststart).
Timing: the first video frame gets pts = 1/59.94 s (one field), so clip currentTime t shows video time
`start - 1/59.94 + t`. Verified against the source on three clips (correlation 0.9999 at that offset).

Usage
  python3 -I make_clips.py VIDEO JOBS_JSON OUT_DIR [--workers 4] [--crf 22]
    JOBS_JSON: [{"name": "sg_bib06", "start": 1039.45, "dur": 105.0}, ...]
"""
import json, os, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor


CRF = "22"                                    # x264 quality; --crf N on the command line (higher = smaller files)


def cut(video, job, out_dir):
    out = os.path.join(out_dir, job["name"] + ".mp4")
    if os.path.exists(out) and os.path.getsize(out) > 0:
        return job["name"], "exists", 0.0
    tmp = out + ".part.mp4"
    t0 = time.time()
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", f"{job['start']:.3f}", "-t", f"{job['dur']:.3f}", "-i", video,
           "-vf", "bwdif=1,scale=1280:720", "-c:v", "libx264", "-preset", "veryfast", "-crf", CRF, "-pix_fmt", "yuv420p",
           "-g", "30", "-c:a", "aac", "-b:a", "128k", "-ac", "2", "-movflags", "+faststart", tmp]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        return job["name"], "FAILED: " + r.stderr[-300:], time.time() - t0
    os.replace(tmp, out)
    return job["name"], "ok", time.time() - t0


def main():
    video, jobs_json, out_dir = sys.argv[1], sys.argv[2], sys.argv[3]
    workers = int(sys.argv[sys.argv.index("--workers") + 1]) if "--workers" in sys.argv else 4
    global CRF
    if "--crf" in sys.argv:
        CRF = str(int(sys.argv[sys.argv.index("--crf") + 1]))
    os.makedirs(out_dir, exist_ok=True)
    jobs = json.load(open(jobs_json))
    t0 = time.time()
    with ThreadPoolExecutor(workers) as ex:
        for name, status, dt in ex.map(lambda j: cut(video, j, out_dir), jobs):
            print(f"{name}: {status} ({dt:.0f}s)", flush=True)
    print(f"done {len(jobs)} clips in {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
