"""
Figure: Downhill run comparison from broadcast OCR + camera-view alignment.

Top:    time gap of run B vs run A along run A's elapsed time
          - official gaps at the timing points (OCR of the on-screen split times)  [MEASURED]
          - camera-view alignment curve (start+finish pinned), weak-match stretches greyed  [ESTIMATED]
          - naive baseline: final gap spread linearly  (for honesty)
          - per-sector gain/loss labels from the official splits
Bottom: LIVE SPEED gauge readings of both runs (OCR, only when the broadcast shows the gauge) and the
        one-decimal speeds displayed at timing points.

Usage
  python3 -I plot_dh_comparison.py ALIGN_CSV RUN_A_JSON RUN_B_JSON OUT_PNG "Name A" "Name B"
"""
import csv, json, sys
import cv2
import numpy as np


def main():
    ac, ja, jb, out = sys.argv[1:5]
    na, nb = (sys.argv[5], sys.argv[6]) if len(sys.argv) > 6 else ("Run A", "Run B")
    P = list(csv.DictReader(open(ac)))
    ta = np.array([float(r["t_run_A_s"]) for r in P]); d = np.array([float(r["delta_B_minus_A_s"]) for r in P])
    sim = np.array([float(r["similarity"]) for r in P])
    A, B = json.load(open(ja)), json.load(open(jb))
    oa = [o["value_s"] for o in A["official_times"]]; ob = [o["value_s"] for o in B["official_times"]]
    W, H = 1600, 940; img = np.full((H, W, 3), 255, np.uint8)
    L, R = 110, 40; T1, B1 = 80, 470; T2, B2 = 560, 880
    tmax = oa[-1]; X = lambda t: int(L + t / tmax * (W - L - R))
    dmin, dmax = -0.6, 1.0; Y1 = lambda v: int(B1 - (v - dmin) / (dmax - dmin) * (B1 - T1))
    font = cv2.FONT_HERSHEY_SIMPLEX
    # axes + grid
    for v in np.arange(dmin, dmax + 1e-9, 0.2):
        cv2.line(img, (L, Y1(v)), (W - R, Y1(v)), (235, 235, 235) if abs(v) > 1e-9 else (120, 120, 120), 1)
        cv2.putText(img, f"{v:+.1f}s", (40, Y1(v) + 5), font, 0.45, (90, 90, 90), 1, cv2.LINE_AA)
    for t in range(0, int(tmax) + 1, 10):
        cv2.putText(img, f"{t}s", (X(t) - 10, B2 + 24), font, 0.45, (90, 90, 90), 1, cv2.LINE_AA)
    # sectors: vertical lines at A's split times + gain/loss labels
    prev_t, prev_g = 0.0, 0.0
    for k, (sa, sb) in enumerate(zip(oa, ob)):
        cv2.line(img, (X(sa), T1), (X(sa), B2), (210, 210, 210), 1)
        g = sb - sa; sec = g - prev_g
        col = (40, 40, 200) if sec > 0 else (40, 150, 40)
        cv2.putText(img, f"S{k + 1} {sec:+.2f}s", (X((prev_t + sa) / 2) - 35, T1 + 18), font, 0.5, col, 1, cv2.LINE_AA)
        prev_t, prev_g = sa, g
    # baseline
    fa, fb = oa[-1], ob[-1]
    for t in np.arange(0, fa, 1.0):
        cv2.line(img, (X(t), Y1((fb - fa) * t / fa)), (X(t + 0.5), Y1((fb - fa) * (t + 0.5) / fa)), (150, 150, 150), 2, cv2.LINE_AA)
    # raw DTW path (thin, light) and the physically smoothed gap (bold; grey where the match is weak)
    for i in range(1, len(ta)):
        cv2.line(img, (X(ta[i - 1]), Y1(d[i - 1])), (X(ta[i]), Y1(d[i])), (235, 205, 170), 1, cv2.LINE_AA)
    if "delta_smoothed_s" in P[0]:
        sm = np.array([float(r["delta_smoothed_s"]) for r in P])
        for i in range(1, len(ta)):
            col = (200, 120, 30) if sim[i] >= 0.4 else (170, 170, 170)
            cv2.line(img, (X(ta[i - 1]), Y1(sm[i - 1])), (X(ta[i]), Y1(sm[i])), col, 4, cv2.LINE_AA)
    # official gaps
    for k_, (sa, sb) in enumerate(zip(oa, ob)):
        g = sb - sa
        cv2.circle(img, (X(sa), Y1(g)), 8, (30, 30, 220), -1, cv2.LINE_AA)
        cv2.putText(img, f"{g:+.2f}", (X(sa) + 10, Y1(g) - 10), font, 0.55, (30, 30, 220), 2, cv2.LINE_AA)
    cv2.circle(img, (X(0), Y1(0)), 6, (30, 30, 220), -1)
    cv2.putText(img, f"Time gap {nb} vs {na} (+ = {nb.split()[-1]} behind), along {na.split()[-1]}'s elapsed time. S1..S5 = sector gain(-)/loss(+) from official splits", (L, 40), font, 0.55, (0, 0, 0), 1, cv2.LINE_AA)
    lg = [((30, 30, 220), "official gap at timing points (OCR of broadcast graphics) - MEASURED"),
          ((200, 120, 30), "camera-view alignment, physically smoothed, start+finish pinned - ESTIMATED (grey = weak match)"),
          ((235, 205, 170), "raw camera-view match path (noisy: swings faster than physics allows)"),
          ((150, 150, 150), "naive baseline: final gap spread evenly")]
    for i, (c, s) in enumerate(lg):
        cv2.line(img, (L + 10, B1 - 92 + 22 * i), (L + 40, B1 - 92 + 22 * i), c, 3)
        cv2.putText(img, s, (L + 50, B1 - 87 + 22 * i), font, 0.45, (40, 40, 40), 1, cv2.LINE_AA)
    # speed panel
    vmin, vmax = 60, 130; Y2 = lambda v: int(B2 - (v - vmin) / (vmax - vmin) * (B2 - T2))
    for v in range(vmin, vmax + 1, 10):
        cv2.line(img, (L, Y2(v)), (W - R, Y2(v)), (235, 235, 235), 1)
        cv2.putText(img, f"{v}", (60, Y2(v) + 5), font, 0.45, (90, 90, 90), 1, cv2.LINE_AA)
    for J, col, nm in ((A, (200, 90, 20), na), (B, (20, 130, 230), nb)):
        for t, v in J["live_speed_1hz"]:
            if vmin <= v <= vmax:
                cv2.circle(img, (X(t), Y2(v)), 4, col, -1, cv2.LINE_AA)
        for o in J["official_times"]:
            if o.get("speed_kmh_at_point"):
                cv2.drawMarker(img, (X(o["value_s"]), Y2(o["speed_kmh_at_point"])), col, cv2.MARKER_DIAMOND, 16, 3)
                cv2.putText(img, f"{o['speed_kmh_at_point']:.1f}", (X(o["value_s"]) + 8, Y2(o["speed_kmh_at_point"]) + (16 if col[0] < 100 else -8)), font, 0.45, col, 1, cv2.LINE_AA)
    cv2.putText(img, f"LIVE SPEED km/h read from the broadcast gauge (dots, 1/s; only when shown)  -  diamonds: speed at timing points.  Blue = {na}, orange = {nb}",
                (L, T2 - 14), font, 0.5, (0, 0, 0), 1, cv2.LINE_AA)
    cv2.imwrite(out, img); print("wrote", out)


if __name__ == "__main__":
    main()
