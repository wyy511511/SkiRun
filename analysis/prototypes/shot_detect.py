"""
Camera-cut (shot boundary) detection for a window of the broadcast feed.

Decodes the window at 96x54 through an ffmpeg pipe (software decode: VideoToolbox rejects this
interlaced H.264 stream; ~7.7x realtime on an M2), scores every frame by HSV-histogram distance +
mean absolute grey difference, and keeps local peaks well above the local median.

Usage
  python3 shot_detect.py VIDEO START_SEC DUR_SEC OUT_PREFIX

Writes
  OUT_PREFIX_shots.json   {"start", "fps", "n", "cuts": [frame indices], "score": [...]}
  OUT_PREFIX_gray.npy     every frame as 54x96 uint8 grey (input for align_runs_dtw.py)
                          ~5.2 KB/frame -> ~110 MB per 12 minutes; mind the disk.
Prints each shot's start time and duration.

Known gaps: dissolves/wipes (FIS stingers) show up as 1-3 short "shots" - useful as replay markers.
"""
import json, subprocess, sys, time
import cv2
import numpy as np

W, H = 96, 54


def main():
    video, start, dur, out = sys.argv[1], float(sys.argv[2]), float(sys.argv[3]), sys.argv[4]
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-ss", str(start), "-t", str(dur), "-i", video,
           "-vf", f"scale={W}:{H}:flags=area", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"]
    t0 = time.time()
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, bufsize=10 ** 8)
    fb, frames = W * H * 3, []
    while True:
        b = p.stdout.read(fb)
        if len(b) < fb:
            break
        frames.append(np.frombuffer(b, np.uint8).reshape(H, W, 3))
    p.wait()
    F = np.stack(frames); n = len(F); fps = 30000 / 1001
    print(f"decoded {n} frames ({n / fps:.1f}s) in {time.time() - t0:.1f}s")

    hs = []
    for f in F:
        hsv = cv2.cvtColor(f, cv2.COLOR_RGB2HSV)
        h = cv2.calcHist([hsv], [0, 1, 2], None, [8, 4, 4], [0, 180, 0, 256, 0, 256]).flatten()
        hs.append(h / (h.sum() + 1e-9))
    hs = np.array(hs); g = F.mean(axis=3)
    score = np.r_[0, 0.5 * np.abs(np.diff(hs, axis=0)).sum(1)] + np.r_[0, np.abs(np.diff(g, axis=0)).mean((1, 2))] / 64

    cuts = [0]
    for i in range(1, n):
        loc = np.median(score[max(1, i - 15):i + 15])
        if score[i] > max(0.25, 4 * loc) and score[i] == score[max(1, i - 3):i + 4].max() and i - cuts[-1] > 4:
            cuts.append(i)

    np.save(out + "_gray.npy", g.astype(np.uint8))
    json.dump({"start": start, "fps": fps, "n": n, "cuts": cuts, "score": score.round(4).tolist()},
              open(out + "_shots.json", "w"))
    print("cuts:", len(cuts) - 1)
    for a, b in zip(cuts, cuts[1:] + [n]):
        t = start + a / fps
        print(f"{int(t // 60)}:{t % 60:05.2f}  dur {(b - a) / fps:6.2f}s")


if __name__ == "__main__":
    main()
