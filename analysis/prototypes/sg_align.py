"""
Super-G (clean feed) timing pipeline on top of the frame index (index_video.py) and the run list
(find_runs.py):

  1. START  - each run's push-off, transferred from reference runs whose push-off was read by eye
              from a start-gate camera (wand close-up / side / behind view). The first seconds after
              the start (wide start shot, first course camera) are aligned to each reference with
              open-ended DTW at the full 29.97 fps, and the push-off is carried over assuming both
              racers take the same time over the first 1-6 s. Several references -> median.
  2. ALIGN  - whole run vs a reference run: monotonic DTW on camera-view fingerprints (0.1 s grid,
              +/-15 s band), start pinned, finish pinned only when an official time is given,
              then the confidence-weighted physical smoothing validated on the Downhill.
  3. OUTPUT - per run: push-off, predicted finish, gap curve vs the reference, match confidence.

Usage
  python3 -I sg_align.py INDEX_DIR RUNS_JSON MANUAL_JSON OUT_JSON
    MANUAL_JSON: {"bibs": {"6": {"push": 1059.45, "src": "side view"}, ...},
                  "official": {"6": 66.77, ...}, "reference_bib": 6}
"""
import glob, json, os, sys
import cv2
import numpy as np

FPS = 30000 / 1001


class Index:
    """Random access to the per-frame 27x48 grey thumbnails of all chunks."""

    def __init__(self, d):
        self.chunks = []
        for mp in glob.glob(os.path.join(d, "*_meta.json")):
            m = json.load(open(mp))
            g = np.memmap(mp.replace("_meta.json", "_g48.u8"), np.uint8, "r", shape=(m["n"], m["h"], m["w"]))
            self.chunks.append((m["start"], m["n"], g))
        self.chunks.sort(key=lambda c: c[0])

    def frames(self, t0, t1, step=1):
        """Thumbnails for video time [t0, t1) every `step` frames, plus their times."""
        out, ts = [], []
        for start, n, g in self.chunks:
            a, b = max(t0, start), min(t1, start + n / FPS)
            if a >= b:
                continue
            i0, i1 = int(np.ceil((a - start) * FPS)), int(np.ceil((b - start) * FPS))
            idx = np.arange(i0, i1, step)
            out.append(np.asarray(g[idx])); ts.append(start + idx / FPS)
        return np.concatenate(out), np.concatenate(ts)


def feats(G):
    out = np.empty((len(G), G.shape[1] * G.shape[2] * 2), np.float32)
    for k, g in enumerate(G):
        g = g.astype(np.float32)
        e = cv2.GaussianBlur(np.hypot(cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1)), (3, 3), 0)
        v = np.concatenate([(g - g.mean()).ravel() / (g.std() + 1e-3), e.ravel() / (e.mean() + 1e-3) * 0.5])
        out[k] = v / (np.linalg.norm(v) + 1e-9)
    return out


def dtw(C, band=None, open_begin=False, open_end=False):
    """Monotonic DTW on a cost matrix C (n reference x m target). Returns path [(i, j)]."""
    n, m = C.shape
    D = np.full((n + 1, m + 1), np.inf); D[0, 0] = 0
    if open_begin:
        D[0, :] = 0
    P = np.zeros((n + 1, m + 1), np.int8)
    for i in range(1, n + 1):
        lo, hi = (1, m) if band is None else (max(1, i - band), min(m, i + band))
        for j in range(lo, hi + 1):
            c = C[i - 1, j - 1]
            o = (D[i - 1, j - 1] + c, D[i - 1, j] + c * 1.2, D[i, j - 1] + c * 1.2)
            k = int(np.argmin(o)); D[i, j] = o[k]; P[i, j] = k
    i, j = n, (int(np.argmin(D[n, 1:])) + 1 if open_end else m)
    path = []
    while i > 0 and j > 0:
        path.append((i - 1, j - 1)); k = P[i, j]
        if k == 0:
            i, j = i - 1, j - 1
        elif k == 1:
            i -= 1
        else:
            j -= 1
        if open_begin and i == 0:
            break
    return path[::-1]


def transfer_start(ix, ref_push, x_rough, tau=(1.0, 6.0)):
    """Estimate run X's push-off from a reference push-off by aligning the first seconds (full fps)."""
    Gr, Tr = ix.frames(ref_push - 0.5, ref_push + 9.0)
    Gx, Tx = ix.frames(x_rough - 4.0, x_rough + 12.0)
    Fr, Fx = feats(Gr), feats(Gx)
    S = Fr @ Fx.T
    path = dtw(1 - S, open_begin=True, open_end=True)
    cand, sims = [], []
    for i, j in path:
        t = Tr[i] - ref_push
        if tau[0] <= t <= tau[1]:
            cand.append(Tx[j] - t); sims.append(S[i, j])
    cand = np.array(cand)
    return float(np.median(cand)), float(np.mean(sims)), float(np.percentile(cand, 75) - np.percentile(cand, 25))


def align_run(ix, ref_push, ref_dur, x_push, x_dur=None, step=3, band_s=15.0, period_s=10.0):
    """Gap of X relative to the reference along the reference's run. x_dur=None -> free finish."""
    Gr, Tr = ix.frames(ref_push, ref_push + ref_dur, step)
    span = x_dur if x_dur is not None else ref_dur + band_s
    Gx, Tx = ix.frames(x_push, x_push + span, step)
    S = feats(Gr) @ feats(Gx).T
    dt = step / FPS
    path = dtw(1 - S, band=int(band_s / dt), open_end=x_dur is None)
    n = len(Tr)
    sims = np.array([S[a, b] for a, b in path])
    gap = np.zeros(n); wsum = np.zeros(n)
    for (a, b), s in zip(path, sims):
        w = max(s, 0.0) ** 2 if s >= 0.4 else 0.01
        gap[a] += w * ((Tx[b] - x_push) - (Tr[a] - ref_push)); wsum[a] += w
    y = np.where(wsum > 0, gap / np.maximum(wsum, 1e-9), 0.0); W = wsum.copy()
    W[0], y[0] = 1e6, 0.0
    if x_dur is not None:
        W[-1], y[-1] = 1e6, x_dur - ref_dur
    lam = (period_s / dt / (2 * np.pi)) ** 4
    D2 = np.diff(np.eye(n), 2, axis=0)
    smooth = np.linalg.solve(np.diag(W) + lam * D2.T @ D2, W * y)
    raw = np.full(n, np.nan); sim_at = np.zeros(n)
    for (a, b), s in zip(path, sims):
        raw[a] = (Tx[b] - x_push) - (Tr[a] - ref_push); sim_at[a] = max(sim_at[a], s)
    return {"t_ref": (Tr - ref_push).round(3).tolist(), "gap_smooth": smooth.round(4).tolist(),
            "gap_raw": np.where(np.isnan(raw), None, np.round(raw, 3)).tolist(),
            "sim": sim_at.round(3).tolist(), "locked_pct": float(np.mean(sims >= 0.6) * 100),
            "weak_pct": float(np.mean(sims < 0.4) * 100), "finish_gap": float(smooth[-1])}


def align_run2(ix, ref_push, ref_dur, x_push, x_dur=None, step=3, band_s=15.0, period_s=10.0, pen=0.05,
               tukey_c=0.30):
    """Version 2 of the run alignment (Super-G):
    - one target frame per reference frame, target advances 0/1/2 grid steps per reference step
      (no built-in preference for 'gap stays constant'; a small penalty `pen` per speed change);
    - each matched point is weighted by its similarity AND by how unambiguous it is (best match clearly
      better than the best match >0.7 s away; tight close-ups on white snow fail this test);
    - robust (Tukey) penalised-least-squares smoothing: outliers lose their weight."""
    Gr, Tr = ix.frames(ref_push, ref_push + ref_dur + 1e-6, step)
    span = (x_dur if x_dur is not None else ref_dur + band_s) + 0.5
    Gx, Tx = ix.frames(x_push, x_push + span, step)
    S = feats(Gr) @ feats(Gx).T
    n, m = S.shape; dt = step / FPS; band = int(band_s / dt)
    jj = np.arange(m)
    C = 1 - S
    C[np.abs(jj[None, :] - np.arange(n)[:, None]) > band] = 9.0
    D = np.full((n, m), np.inf); B = np.zeros((n, m), np.int8)
    D[0, 0] = C[0, 0]
    for i in range(1, n):
        prev = D[i - 1]
        stack = np.vstack([prev + pen, np.r_[np.inf, prev[:-1]], np.r_[np.inf, np.inf, prev[:-2]] + pen])
        k = stack.argmin(0); B[i] = k
        D[i] = C[i] + stack[k, jj]
    j = int(np.argmin(D[-1])) if x_dur is None else min(m - 1, int(np.argmin(np.abs((Tx - x_push) - x_dur))))
    pj = np.zeros(n, int); pj[-1] = j
    for i in range(n - 1, 0, -1):
        j -= int(B[i, j]); pj[i - 1] = j
    t_ref = Tr - ref_push
    y = (Tx[pj] - x_push) - t_ref
    sim = S[np.arange(n), pj]
    # ambiguity: best match vs best match more than 0.7 s away from it (inside the band)
    amb = np.zeros(n); k7 = int(round(0.7 / dt))
    for i in range(n):
        lo, hi = max(0, i - band), min(m, i + band + 1)
        row = S[i, lo:hi]; b = int(np.argmax(row))
        mask = np.ones(len(row), bool); mask[max(0, b - k7): b + k7 + 1] = False
        amb[i] = (row[mask].max() / max(row[b], 1e-6)) if mask.any() else 0.0
    w = (np.clip(sim - 0.3, 0, None) / 0.7) ** 2 * np.clip((1 - amb) / 0.10, 0.02, 1.0)
    W = w.copy(); yy = y.copy()
    W[0], yy[0] = 1e6, 0.0
    if x_dur is not None:
        W[-1], yy[-1] = 1e6, x_dur - ref_dur
    lam = (period_s / dt / (2 * np.pi)) ** 4
    D2 = np.diff(np.eye(n), 2, axis=0); P = lam * D2.T @ D2
    u = np.ones(n)
    for _ in range(6):
        z = np.linalg.solve(np.diag(W * u) + P, W * u * yy)
        r = (yy - z) / tukey_c
        u = np.where(np.abs(r) < 1, (1 - r ** 2) ** 2, 0.0); u[0] = 1
        if x_dur is not None:
            u[-1] = 1
    return {"t_ref": t_ref.round(3).tolist(), "gap_smooth": z.round(4).tolist(), "gap_raw": y.round(3).tolist(),
            "sim": sim.round(3).tolist(), "ambiguity": amb.round(3).tolist(), "weight": (w * u).round(4).tolist(),
            "trusted_pct": float(np.mean(w * u > 0.2) * 100), "finish_gap": float(z[-1]),
            "finish_raw": float(y[-1])}


def main():
    d, runs_json, manual_json, out = sys.argv[1:5]
    ix = Index(d)
    man = json.load(open(manual_json))
    runs = [c for c in json.load(open(runs_json))["candidates"] if c["score_full"] >= 0.5 or c["score_first20s"] >= 0.6]
    runs = [r for r in runs if r["t_video"] < 8000]          # drop the end-of-show replay of the winner
    pushes = {int(b): v["push"] for b, v in man["bibs"].items()}
    # 1. leave-one-out check of the start transfer on the runs whose push-off was read by eye
    loo = []
    for b, p in pushes.items():
        rough = runs[b - 1]["t_video"]
        ests = [transfer_start(ix, pushes[r], rough)[0] for r in pushes if r != b]
        loo.append({"bib": b, "manual": p, "estimate": float(np.median(ests)), "error": float(np.median(ests) - p),
                    "per_reference": [round(e - p, 3) for e in ests]})
        print(f"LOO bib {b:2d}: manual {p:.2f}  estimate {np.median(ests):.2f}  error {np.median(ests) - p:+.3f}  "
              f"(per ref {[round(e - p, 2) for e in ests]})")
    # 2. push-off for every run (manual when available, else transferred)
    table = []
    for k, r in enumerate(runs, start=1):
        if k in pushes:
            table.append({"bib": k, "push": pushes[k], "push_src": "manual: " + man["bibs"][str(k)]["src"]})
            continue
        est = [transfer_start(ix, pushes[b], r["t_video"]) for b in pushes]
        p = float(np.median([e[0] for e in est])); spread = float(np.ptp([e[0] for e in est]))
        table.append({"bib": k, "push": round(p, 3), "push_src": "video transfer", "ref_spread": round(spread, 3),
                      "start_match": round(float(np.mean([e[1] for e in est])), 3)})
        print(f"bib {k:2d}: push-off {p:8.2f}  (refs spread {spread:.2f}s, start-view match {np.mean([e[1] for e in est]):.2f})")
    # 3. align every run to the reference run
    ref = int(man["reference_bib"]); ref_push = next(t["push"] for t in table if t["bib"] == ref)
    ref_dur = man["official"][str(ref)]
    for t in table:
        if t["bib"] == ref:
            continue
        off = man["official"].get(str(t["bib"]))
        free = align_run(ix, ref_push, ref_dur, t["push"])
        t["free_finish_gap"] = round(free["finish_gap"], 3)
        t["free_locked_pct"] = round(free["locked_pct"], 1)
        t["align_free"] = free
        if off is not None:
            t["official_time"] = off
            t["official_gap"] = round(off - ref_dur, 3)
            t["align_pinned"] = align_run(ix, ref_push, ref_dur, t["push"], off)
        print(f"bib {t['bib']:2d}: free finish gap {free['finish_gap']:+.2f}s  locked {free['locked_pct']:.0f}%  "
              f"weak {free['weak_pct']:.0f}%" + (f"  official {off - ref_dur:+.2f}" if off else ""))
    json.dump({"reference_bib": ref, "reference_push": ref_push, "reference_time": ref_dur,
               "start_check": loo, "runs": table}, open(out, "w"))
    print("wrote", out)


if __name__ == "__main__":
    main()
