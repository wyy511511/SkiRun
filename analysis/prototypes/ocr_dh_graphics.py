"""
Read the Downhill broadcast graphics ("DTY" = dirty feed) with OCR: running race clock + LIVE SPEED gauge.

The DH feed shows (1920x1080 coordinates):
  * running clock, bottom right (dark digits on a light box), 0.1 s while running, 0.01 s at splits/finish
  * "LIVE SPEED km/h" gauge, bottom centre-left: integer km/h live, one-decimal km/h at timing points
Glyphs are dark grey on light boxes, so a FIXED darkness threshold (gray < 110) isolates them far better
than Otsu (bright snow / hexagon patterns break Otsu). Tesseract 5, single-line mode, digit whitelist.
Readings that do not match the expected formats are dropped (e.g. when a name bar covers the clock spot).

Usage
  python3 -I ocr_dh_graphics.py VIDEO START_S END_S OUT_CSV [--fps 29.97]
Output CSV: video_t_s, clock_raw, clock_s, speed_raw, speed_kmh
Then:  python3 -I ocr_dh_graphics.py --analyse OUT_CSV [OUT_JSON]
       -> start time from clock ticks (use full frame rate: the tick phase must drift across frames),
          official split/finish times (2-decimal displays held >= 1 s) with the speed shown at each point,
          LIVE SPEED trace.
"""
import csv, re, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
import cv2
import numpy as np

CLOCK_BOX = (1500, 925, 1920, 978)     # x0, y0, x1, y1
SPEED_BOX = (845, 950, 1005, 1010)
T_DARK = 110
CLOCK_RE = re.compile(r'^(?:(\d{1,2}):)?(\d{1,2})\.(\d{1,2})$')
SPEED_RE = re.compile(r'^(\d{2,3})(?:\.(\d))?$')


def prep(img, scale=3, pad=12):
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    b = np.where(g < T_DARK, 0, 255).astype(np.uint8)
    b = cv2.resize(b, None, fx=scale, fy=scale, interpolation=cv2.INTER_NEAREST)
    return cv2.copyMakeBorder(b, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=255)


def tess(b):
    if b.min() == 255:          # nothing dark in the box -> no graphic
        return ''
    ok, png = cv2.imencode('.png', b)
    r = subprocess.run(["tesseract", "stdin", "stdout", "--psm", "7", "-c", "tessedit_char_whitelist=0123456789:."],
                       input=png.tobytes(), capture_output=True)
    return r.stdout.decode().strip()


CLOCK_MIN_SEARCH = re.compile(r'(\d):(\d{2})\.(\d{1,2})(?!\d{2})')     # tolerant: '71:29.84' -> 1:29.84
CLOCK_SEC_SEARCH = re.compile(r'(?<![\d:])(\d{1,2})\.(\d{1,2})(?!\d)')


def parse_clock(s):
    s = s.strip()
    m = CLOCK_RE.match(s)
    if not m:                                  # tolerate stray glyphs around the time
        m2 = CLOCK_MIN_SEARCH.search(s) or CLOCK_SEC_SEARCH.search(s)
        if not m2:
            return None
        if m2.re is CLOCK_MIN_SEARCH:
            mins, secs, frac = int(m2.group(1)), int(m2.group(2)), m2.group(3)
        else:
            mins, secs, frac = 0, int(m2.group(1)), m2.group(2)
        if secs >= 60:
            return None
        v = mins * 60 + secs + int(frac) / (10 ** len(frac))
        return round(v, 2) if 0 <= v < 200 else None
    mins, secs, frac = int(m.group(1) or 0), int(m.group(2)), m.group(3)
    if secs >= 60 or (m.group(1) is None and secs >= 60):
        return None
    v = mins * 60 + secs + int(frac) / (10 ** len(frac))
    return round(v, 2) if 0 <= v < 200 else None


def parse_speed(s):
    m = SPEED_RE.match(s)
    if not m:
        return None
    v = float(s)
    return v if 20 <= v <= 160 else None


def extract(video, start, end, out_csv, fps=10.0):
    W, H = 1920, 1080
    native = fps >= 29.9                      # every frame, exact 30000/1001 timestamps
    if native:
        fps = 30000 / 1001
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-ss", str(start), "-t", str(end - start), "-i", video] + \
          ([] if native else ["-vf", f"fps={fps}"]) + ["-pix_fmt", "bgr24", "-f", "rawvideo", "-"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, bufsize=10 ** 8)
    jobs, i = [], 0
    with ThreadPoolExecutor(max_workers=8) as ex:
        while True:
            buf = p.stdout.read(W * H * 3)
            if len(buf) < W * H * 3:
                break
            f = np.frombuffer(buf, np.uint8).reshape(H, W, 3)
            x0, y0, x1, y1 = CLOCK_BOX; c = prep(f[y0:y1, x0:x1].copy())
            x0, y0, x1, y1 = SPEED_BOX; s = prep(f[y0:y1, x0:x1].copy())
            jobs.append((start + i / fps, ex.submit(tess, c), ex.submit(tess, s)))
            i += 1
        rows = [(round(t, 3), jc.result(), js.result()) for t, jc, js in jobs]
    p.wait()
    with open(out_csv, "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(["video_t_s", "clock_raw", "clock_s", "speed_raw", "speed_kmh"])
        for t, c, s in rows:
            pc, ps = parse_clock(c), parse_speed(s)
            w.writerow([t, c, "" if pc is None else pc, s, "" if ps is None else ps])
    print(f"wrote {len(rows)} rows -> {out_csv}")


def start_from_ticks(T, C, run, med):
    """Each observed 0.1 s clock tick between consecutive frames (c -> c+0.1) brackets the start:
    t0 in (t1 - c2, t2 - c2]. Vote over a 1 ms grid; OCR misreads only add scattered votes.
    Because 0.1 s is not a multiple of the frame period, the tick phase drifts across the run and the
    intersection shrinks well below one frame. Result includes the (constant) graphics latency."""
    lo_b, hi_b = [], []
    idx = np.where(run)[0]
    for a, b in zip(idx, idx[1:]):
        if b - a == 1 and abs((C[b] - C[a]) - 0.1) < 1e-6:
            lo_b.append(T[a] - C[b]); hi_b.append(T[b] - C[b])
    if not lo_b:
        return None
    grid = np.arange(med - 0.3, med + 0.3, 0.001)
    votes = np.zeros_like(grid)
    for lo, hi in zip(lo_b, hi_b):
        votes += (grid > lo) & (grid <= hi)
    best = votes.max(); sel = grid[votes >= best - 0.5]
    return sel.min(), sel.max(), int(best), len(lo_b)


def analyse(path, out_json=None):
    import json
    rows = list(csv.DictReader(open(path)))
    T = np.array([float(r["video_t_s"]) for r in rows])
    raw = [r["clock_raw"] for r in rows]; sraw = [r["speed_raw"] for r in rows]
    C = np.array([np.nan if parse_clock(s) is None else parse_clock(s) for s in raw])      # re-parse raw OCR
    S = np.array([np.nan if parse_speed(s) is None else parse_speed(s) for s in sraw])
    ndec = [len(m.group(1)) if (m := re.search(r'\.(\d{1,2})(?!\d{2})', s)) else 0 for s in raw]
    n = len(rows); dt = np.median(np.diff(T))
    print(f"{n} samples @ {1/dt:.2f}/s | clock read {np.mean(~np.isnan(C))*100:.0f}% | speed read {np.mean(~np.isnan(S))*100:.0f}%")
    run = np.array([not np.isnan(C[k]) and ndec[k] == 1 for k in range(n)])
    off = T[run] - C[run]
    med = float(np.median(off)); inl = np.abs(off - med) < 0.15
    print(f"running-clock samples {run.sum()}: {inl.mean()*100:.1f}% within 0.15 s of the median offset (rest = OCR misreads)")
    st = start_from_ticks(T, C, run, med)
    if st:
        t0 = (st[0] + st[1]) / 2
        print(f"START (video time, incl. graphics latency) = {t0:.3f} s  [{st[0]:.3f}, {st[1]:.3f}] "
              f"width {(st[1]-st[0])*1000:.0f} ms; {st[2]}/{st[3]} tick intervals agree")
    else:
        t0 = med
    # official times = 2-decimal values HELD on screen: >= 4 frames spanning >= 0.25 s (a running clock
    # changes every 0.1 s, so a misread cannot persist that long) and first shown within [-0.2, +1.5] s of
    # the moment the running clock would have shown that value. Grouped by VALUE, so misreads in between
    # (delta box animating in, finish graphic) do not split the group.
    two = [k for k in range(n) if not np.isnan(C[k]) and ndec[k] == 2]
    by_val = {}
    for k in two:
        by_val.setdefault(round(float(C[k]), 2), []).append(k)
    groups = []
    for v, ks in sorted(by_val.items(), key=lambda kv: kv[1][0]):
        ks = [k for k in ks if T[k] - T[ks[0]] < 8.0]          # one display episode
        if len(ks) >= 4 and T[ks[-1]] - T[ks[0]] >= 0.25 and -0.2 <= T[ks[0]] - t0 - v <= 1.5:
            spd = [S[m] for m in range(ks[0], ks[-1] + 1) if not np.isnan(S[m]) and '.' in sraw[m]]
            fmt = f"{int(v // 60)}:{v % 60:05.2f}" if v >= 60 else f"{v:.2f}"
            groups.append(dict(time_shown=fmt, value_s=v, first_seen_video_s=round(float(T[ks[0]]), 3),
                               shown_for_s=round(float(T[ks[-1]] - T[ks[0]]), 1), frames=len(ks),
                               lag_after_event_s=round(float(T[ks[0]] - t0 - v), 2),
                               speed_kmh_at_point=(max(set(spd), key=spd.count) if spd else None)))
    print("official times on screen (held >= 0.25 s, consistent with the running clock):")
    for g in groups:
        print(f"  {g['time_shown']:>8s}  first seen {g['lag_after_event_s']:+.2f} s after the event, held {g['shown_for_s']} s"
              + (f", speed at point {g['speed_kmh_at_point']} km/h" if g['speed_kmh_at_point'] else ""))
    sv = [(T[k] - t0, S[k]) for k in range(n) if not np.isnan(S[k]) and '.' not in sraw[k]]
    # drop physically impossible readings: differ > 6 km/h from the median of neighbours within +/-0.5 s
    tt = np.array([a for a, _ in sv]); vv = np.array([b for _, b in sv])
    keep = [abs(vv[k] - np.median(vv[np.abs(tt - tt[k]) <= 0.5])) <= 6 for k in range(len(sv))]
    if len(sv):
        print(f"LIVE SPEED outliers removed: {len(sv) - sum(keep)}")
    sv = [p for p, ok in zip(sv, keep) if ok]
    live = []
    if sv:
        last = -9
        for t, v in sv:
            if t - last >= 1.0:
                live.append((round(float(t), 2), float(v))); last = t
        print(f"LIVE SPEED integer readings {len(sv)} ({len(sv)*dt:.0f} s of the run covered); 1/s trace (run s: km/h):")
        for k in range(0, len(live), 10):
            print("  " + "  ".join(f"{t:5.1f}:{v:g}" for t, v in live[k:k + 10]))
    if out_json:
        json.dump(dict(start_video_s=round(t0, 3), start_bound=st[:2] if st else None, official_times=groups,
                       live_speed_1hz=live), open(out_json, "w"), indent=1)
        print("wrote", out_json)


if __name__ == "__main__":
    if sys.argv[1] == "--analyse":
        analyse(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
    else:
        fps = float(sys.argv[sys.argv.index("--fps") + 1]) if "--fps" in sys.argv else 10.0
        extract(sys.argv[1], float(sys.argv[2]), float(sys.argv[3]), sys.argv[4], fps)
