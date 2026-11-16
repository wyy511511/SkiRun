"""
Find every live run in a broadcast video from its frame index (output of index_video.py).

Idea: a live run shows the same fixed cameras in the same order for every racer. Slide one clean
reference run along the whole video and, at each offset, average how well the views follow the
reference sequence (a few speed ratios are tried, since racers differ by a few percent, and each
reference frame may match anywhere within +/-1.5 s of its expected place). Replays and pauses
only match pieces of the sequence, so they score lower than live runs.

Usage
  python3 -I find_runs.py INDEX_DIR REF_START REF_END OUT_JSON [--min-score 0.35]
    INDEX_DIR : folder holding the c*_meta.json / c*_g48.u8 chunks written by index_video.py
    REF_*     : video seconds of one clean reference run (push-off .. finish)
Writes OUT_JSON with every candidate (offset = video time that lines up with the reference push-off,
full-run score, first-20-s score, best speed ratio) and a 1 Hz "index map" (best-matching
reference second for every video second) for plotting.
"""
import glob, json, os, sys
import cv2
import numpy as np

STEP = 3            # every 3rd frame -> 0.1 s grid
DIL_S = 1.5         # a reference frame may match within +/-1.5 s of its expected place
SLOPES = np.round(np.arange(0.92, 1.081, 0.02), 3)


def load_index(d, step=STEP):
    gs, ts = [], []
    for mp in sorted(glob.glob(os.path.join(d, "*_meta.json")), key=lambda p: json.load(open(p))["start"]):
        m = json.load(open(mp))
        g = np.fromfile(mp.replace("_meta.json", "_g48.u8"), np.uint8).reshape(-1, m["h"], m["w"])
        gs.append(g[::step]); ts.append(m["start"] + np.arange(0, m["n"], step) / m["fps"])
    return np.concatenate(gs), np.concatenate(ts)


def feats(G):
    out = np.empty((len(G), G.shape[1] * G.shape[2] * 2), np.float32)
    for k, g in enumerate(G):
        g = g.astype(np.float32)
        e = cv2.GaussianBlur(np.hypot(cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1)), (3, 3), 0)
        v = np.concatenate([(g - g.mean()).ravel() / (g.std() + 1e-3), e.ravel() / (e.mean() + 1e-3) * 0.5])
        out[k] = v / (np.linalg.norm(v) + 1e-9)
    return out


def main():
    d, r0, r1, out = sys.argv[1], float(sys.argv[2]), float(sys.argv[3]), sys.argv[4]
    min_score = float(sys.argv[sys.argv.index("--min-score") + 1]) if "--min-score" in sys.argv else 0.35
    G, T = load_index(d)
    F = feats(G)
    dt = float(np.median(np.diff(T)))
    ri = np.where((T >= r0) & (T < r1))[0]
    Fr = F[ri]; n, M = len(ri), len(F)
    S = F @ Fr.T                                            # (video samples, reference samples)
    Sd = S.copy(); D = int(round(DIL_S / dt))
    for k in range(1, D + 1):
        np.maximum(Sd[k:], S[:-k], out=Sd[k:]); np.maximum(Sd[:-k], S[k:], out=Sd[:-k])
    best = np.full(M, -1.0, np.float32); best_slope = np.zeros(M, np.float32)
    pre = np.full(M, -1.0, np.float32)
    n20 = int(round(20 / dt))
    for s in SLOPES:
        idx = np.round(np.arange(n) * s).astype(int); L = M - idx[-1]
        acc = np.zeros(L, np.float32); acc20 = np.zeros(L, np.float32)
        for i in range(n):
            col = Sd[idx[i]: idx[i] + L, i]
            acc += col
            if i < n20:
                acc20 += col
        acc /= n; acc20 /= n20
        upd = acc > best[:L]
        best[:L][upd] = acc[upd]; best_slope[:L][upd] = s
        pre[:L] = np.maximum(pre[:L], acc20)
    # candidates: local maxima of the full-run score OR of the first-20-s score (catches DNFs)
    cands = []
    for name, sc in (("full", best), ("first20s", pre)):
        order = np.argsort(-sc)
        taken = np.zeros(M, bool); w = int(round(60 / dt))
        for j in order:
            if sc[j] < min_score:
                break
            if taken[max(0, j - w): j + w].any():
                continue
            taken[j] = True
            cands.append({"by": name, "t_video": round(float(T[j]), 2), "score_full": round(float(best[j]), 3),
                          "score_first20s": round(float(pre[j]), 3), "speed_ratio": float(best_slope[j])})
    # merge candidates found by both detectors (within 10 s)
    cands.sort(key=lambda c: c["t_video"]); merged = []
    for c in cands:
        if merged and c["t_video"] - merged[-1]["t_video"] < 10:
            if c["score_full"] > merged[-1]["score_full"]:
                c["by"] = "both"; merged[-1] = c
            else:
                merged[-1]["by"] = "both"
            continue
        merged.append(c)
    # 1 Hz index map: which reference second each video second looks like most
    am, mx = S.argmax(1), S.max(1); per = int(round(1 / dt)); imap = []
    for j in range(0, M - per, per):
        k = j + int(np.argmax(mx[j:j + per]))
        imap.append([round(float(T[k]), 1), round(float(am[k] * dt), 1), round(float(mx[k]), 3)])
    json.dump({"reference": [r0, r1], "dt": dt, "candidates": merged, "index_map": imap}, open(out, "w"))
    print(f"samples {M}, reference {n} ({n * dt:.1f}s), candidates {len(merged)}")
    for c in merged:
        t = c["t_video"]
        print(f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}  full {c['score_full']:.3f}  "
              f"first20 {c['score_first20s']:.3f}  ratio {c['speed_ratio']:.2f}  ({c['by']})")


if __name__ == "__main__":
    main()
