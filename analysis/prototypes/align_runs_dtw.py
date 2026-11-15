"""
Course-map-free alignment of two runs by camera-view matching (proof of concept).

Idea: broadcast cameras are fixed and operators keep the skier in frame, so the camera VIEW at a
moment encodes WHERE on the course the skier is. Matching views between two runs and solving a
monotonic dynamic-time-warping (DTW) path gives, for each moment of run A, the moment run B was at
the same place:  t_B = f(t_A).
  time delta at that place      = f(t_A) - t_A          (with both clocks zeroed at each run's start)
  instantaneous speed ratio     = v_B / v_A = 1 / f'(t_A)
Path similarity doubles as a confidence score: high = locked on the same view, low = interpolated
(different shots chosen by the director) -> widen the uncertainty band there.

Current fingerprint is deliberately crude (48x27 grey + edge map, skier NOT masked). On racer@10:36
vs bib 3 it locked 53% of the run (similarity >= 0.6) and was weak on 24% (< 0.4).
Next steps: mask the skier, cluster shots into camera IDs, refine with ORB/homography inside
matched shots, use gate passages as hard anchors (Super-G course sheet).

Usage
  python3 align_runs_dtw.py SHOTS_PREFIX A_START A_END B_START B_END [OUT_PNG] [OUT_CSV] [--mask-graphics]
    SHOTS_PREFIX : prefix given to shot_detect.py (needs PREFIX_gray.npy + PREFIX_shots.json covering both runs),
                   or "PREFIX_A,PREFIX_B" when each run was decoded into its own window
    --mask-graphics : blank the bottom 17% and right 12% of the frame (broadcast clock / speed / split boxes
                   on the Downhill "dirty" feed) so on-screen graphics don't drive the matching
    --anchor-end    : force the path to end at both windows' ends (use when *_END are the known finish times)
    --step N        : compare every Nth frame (default 3 = 0.1 s grid; 1 = full frame rate, slower)
    A_*/B_*      : absolute video seconds; *_START should be each run's start (push-off) time
  example (SG video, shot_detect run on 480..1200 s):
    python3 align_runs_dtw.py /tmp/w1 636.0 715.0 744.7 823.0 dtw.png alignment.csv
"""
import json, sys
import cv2
import numpy as np

STEP = 3          # compare every 3rd frame (~10 fps)
BAND_S = 15.0     # runs are assumed within +/-15 s of each other at any point


def main():
    global STEP
    if "--step" in sys.argv:
        STEP = int(sys.argv[sys.argv.index("--step") + 1])
    args = [a for a in sys.argv[1:] if not a.startswith("--") and not (sys.argv[sys.argv.index(a) - 1] == "--step")]
    mask = "--mask-graphics" in sys.argv
    anchor_end = "--anchor-end" in sys.argv     # windows end exactly at each run's (known) finish
    pres = args[0].split(",")
    A = (float(args[1]), float(args[2])); B = (float(args[3]), float(args[4]))
    out_png = args[5] if len(args) > 5 else "dtw.png"
    out_csv = args[6] if len(args) > 6 else "alignment.csv"
    src = []
    for pre in pres:
        meta = json.load(open(pre + "_shots.json"))
        src.append((np.load(pre + "_gray.npy"), meta["fps"], meta["start"]))
    fps = src[0][1]

    def feats(a, b, which):
        G, fps_, T0 = src[min(which, len(src) - 1)]
        out = []
        for i in range(int(round((a - T0) * fps_)), int(round((b - T0) * fps_)), STEP):
            g = G[i].astype(np.float32)
            if mask:
                h, w = g.shape; g = g.copy()
                fill = np.median(g[: int(h * 0.83), : int(w * 0.88)])
                g[int(h * 0.83):, :] = fill; g[:, int(w * 0.88):] = fill
            g = cv2.resize(g, (48, 27), interpolation=cv2.INTER_AREA)
            e = cv2.GaussianBlur(np.hypot(cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1)), (3, 3), 0)
            v = np.concatenate([(g - g.mean()).ravel() / (g.std() + 1e-3), e.ravel() / (e.mean() + 1e-3) * 0.5])
            out.append(v / np.linalg.norm(v))
        return np.array(out)

    FA, FB = feats(*A, 0), feats(*B, 1)
    S = FA @ FB.T; C = 1 - S
    n, m = C.shape; dt = STEP / fps; band = int(BAND_S / dt)
    D = np.full((n + 1, m + 1), np.inf); D[0, 0] = 0; P = np.zeros((n + 1, m + 1), np.int8)
    for i in range(1, n + 1):
        for j in range(max(1, i - band), min(m, i + band) + 1):
            c = C[i - 1, j - 1]
            opts = (D[i - 1, j - 1] + c, D[i - 1, j] + c * 1.2, D[i, j - 1] + c * 1.2)
            k = int(np.argmin(opts)); D[i, j] = opts[k]; P[i, j] = k
    i, j = n, (m if anchor_end else int(np.argmin(D[n, 1:])) + 1)   # pinned or free end in run B
    path = []
    while i > 0 and j > 0:
        path.append((i - 1, j - 1)); k = P[i, j]
        i, j = (i - 1, j - 1) if k == 0 else (i - 1, j) if k == 1 else (i, j - 1)
    path = path[::-1]

    sims = np.array([S[a, b] for a, b in path])
    print(f"path points {len(path)} | locked (sim>=0.6) {np.mean(sims >= 0.6) * 100:.0f}% | weak (<0.4) {np.mean(sims < 0.4) * 100:.0f}%")

    # Physically constrained smoothing (Whittaker / penalised least squares) of the gap curve:
    # weights = match confidence (weak matches ~ignored), start pinned at 0, finish pinned if --anchor-end,
    # second-difference penalty with LAMBDA chosen from physics (gap trends change over ~10 s, not ~1 s).
    gap = np.zeros(n); wsum = np.zeros(n)
    for (a, b), s in zip(path, sims):
        w = max(s, 0.0) ** 2 if s >= 0.4 else 0.01
        gap[a] += w * (b - a) * dt; wsum[a] += w
    y = np.where(wsum > 0, gap / np.maximum(wsum, 1e-9), 0.0); W = wsum.copy()
    W[0], y[0] = 1e6, 0.0
    if anchor_end:
        W[-1], y[-1] = 1e6, (m - n) * dt
    period = 10.0 / dt                                   # ~10 s cut-off
    lam = (period / (2 * np.pi)) ** 4
    D2 = np.diff(np.eye(n), 2, axis=0)
    smooth = np.linalg.solve(np.diag(W) + lam * D2.T @ D2, W * y)
    slope = np.abs(np.diff(smooth)) / dt
    print(f"smoothed gap: lambda {lam:.0f}, max |d gap/dt| {slope.max():.3f} s/s (raw path max "
          f"{np.max(np.abs(np.diff([(b - a) * dt for a, b in path]))) / dt:.1f} s/s)")
    with open(out_csv, "w") as f:
        f.write("t_run_A_s,t_run_B_s,delta_B_minus_A_s,similarity,confidence,delta_smoothed_s\n")
        for (a, b), s in zip(path, sims):
            conf = "locked" if s >= 0.6 else "weak" if s < 0.4 else "medium"
            f.write(f"{a * dt:.3f},{b * dt:.3f},{b * dt - a * dt:+.3f},{s:.3f},{conf},{smooth[a]:+.4f}\n")
    print("t_run(A)  t_run(B)  delta(B-A)  sim")
    for (a, b), s in zip(path, sims):
        if abs(a * dt - round(a * dt / 5) * 5) < dt / 2:
            print(f"{a * dt:7.1f}s  {b * dt:7.2f}s   {b * dt - a * dt:+6.2f}s   {s:.2f}")

    img = cv2.applyColorMap(((S - S.min()) / (S.max() - S.min()) * 255).astype(np.uint8), cv2.COLORMAP_VIRIDIS)
    for a, b in path:
        img[a, b] = (0, 0, 255)
    img = cv2.resize(img, (m * 2, n * 2), interpolation=cv2.INTER_NEAREST)
    for s in range(0, int(n * dt), 10):
        y = int(s / dt * 2); cv2.putText(img, f"A {s}s", (2, y + 12), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1)
    for s in range(0, int(m * dt), 10):
        x = int(s / dt * 2); cv2.putText(img, f"B {s}", (x + 2, img.shape[0] - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1)
    cv2.imwrite(out_png, img); print("wrote", out_png, out_csv)


if __name__ == "__main__":
    main()
