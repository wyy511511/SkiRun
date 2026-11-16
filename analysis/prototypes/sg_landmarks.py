"""
Landmarks for the Super-G: camera views that (a) come back in many racers' runs and (b) are sharp in time.

A landmark is a short piece of footage (about half a second) from one run - for example the pan past a
banner, a gate, the finish arch. For every other run the program looks for the same half second and
records WHEN that racer was there. Result: a table  landmark x racer -> video time  (like extra split
times read from the picture), plus a coverage count per landmark ("found in 25 of 31 runs").

How a landmark is matched
  - fingerprint per frame: 27x48 grey + edge map (same as the alignment prototypes), 29.97 fps
  - a moment = 2h+1 consecutive frames; similarity of two moments = mean frame similarity along the
    diagonal (both racers move at nearly the same speed over half a second)
  - search +/- 8 s around the expected time in the other run; keep the best peak
  - margin = best peak minus the best score more than 0.7 s away. Small margin = ambiguous (static
    camera, tight close-up on white snow), so the hit is not trusted
  - windows that contain a camera cut are rejected (a cut is the director's choice, not a place)

Consistency (resolve)
  - similar-looking places exist a few seconds apart, so the best peak is sometimes the wrong place
  - for every run the program keeps up to 8 peaks per landmark and picks the chain of peaks whose
    time offset to the other racers changes slowly along the course (a racer cannot be 8 s behind at
    one landmark and 3 s ahead at the next). Peaks that do not fit are dropped.

How landmarks are chosen (discover)
  - every 0.1 s of every run is a candidate; candidates are matched to all other runs (all pairs)
  - a hit counts when score and margin pass and the match also works backwards (cycle check)
  - greedy: take the candidate found in the most runs, reserve +/- SEP s around its hits, repeat

Usage
  python3 -I sg_landmarks.py discover INDEX_DIR RUNS_JS OUT_PREFIX [--replay 8099.88]
      writes OUT_PREFIX.json (landmarks + hits) and prints validation numbers
The functions load_runs / FrameIndex / locate are also used by app/serve.py for hand-picked moments.
"""
import glob, json, math, os, sys, time
import cv2
import numpy as np

FPS = 30000 / 1001
PRE_S, POST_S = 8.0, 80.0          # window around each run's anchor (`cand`)
BAND_S = 8.0                       # search +/- this around the expected time
EXCL_S = 0.7                       # peaks closer than this are "the same peak"
SEP_S = 2.5                        # minimum spacing of landmarks inside one run
H_FINE = 8                         # fine match: 2*8+1 = 17 frames = 0.57 s
S_OK, M_OK = 0.62, 0.05            # confident hit (coarse stage: score and margin)
S_MAYBE = 0.50                     # weakest peak that is kept as a candidate
P_OK = 0.04                        # sharpness needed for a confident hit: score drop 0.7 s away from the peak
N_PEAKS = 8


def feats(G):
    out = np.empty((len(G), G.shape[1] * G.shape[2] * 2), np.float32)
    for k, g in enumerate(G):
        g = g.astype(np.float32)
        e = cv2.GaussianBlur(np.hypot(cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1)), (3, 3), 0)
        v = np.concatenate([(g - g.mean()).ravel() / (g.std() + 1e-3), e.ravel() / (e.mean() + 1e-3) * 0.5])
        out[k] = v / (np.linalg.norm(v) + 1e-9)
    return out


class FrameIndex:
    """Per-frame thumbnails + shot-change scores of the whole video (written by index_video.py).
    Chunk start times are corrected to the true time of their first frame (first frame at or after
    the requested start), and the frame duplicated at a chunk boundary is dropped."""

    def __init__(self, d):
        self.chunks = []
        for mp in glob.glob(os.path.join(d, "*_meta.json")):
            m = json.load(open(mp))
            g = np.memmap(mp.replace("_meta.json", "_g48.u8"), np.uint8, "r", shape=(m["n"], m["h"], m["w"]))
            c = np.memmap(mp.replace("_meta.json", "_cut.f32"), np.float32, "r", shape=(m["n"],))
            t0 = math.ceil(m["start"] * FPS - 1e-6) / FPS
            self.chunks.append((t0, m["n"], g, c))
        self.chunks.sort(key=lambda x: x[0])
        if not self.chunks:
            raise RuntimeError("no index chunks in " + d)

    def frames(self, t0, t1):
        """(thumbnails, times, cut flags) for video time [t0, t1)."""
        G, T, C = [], [], []
        last = -1e9
        for start, n, g, c in self.chunks:
            a, b = max(t0, start, last + 0.5 / FPS), min(t1, start + n / FPS)
            if a >= b:
                continue
            i0, i1 = int(math.ceil((a - start) * FPS - 1e-6)), min(n, int(math.ceil((b - start) * FPS - 1e-6)))
            if i1 <= i0:
                continue
            G.append(np.asarray(g[i0:i1])); T.append(start + np.arange(i0, i1) / FPS)
            lo = max(0, i0 - 15)
            sc = np.asarray(c[lo:i1]).astype(np.float32)
            C.append(_cuts(sc)[i0 - lo:])
            last = T[-1][-1]
        if not G:
            return np.zeros((0, 27, 48), np.uint8), np.zeros(0), np.zeros(0, bool)
        return np.concatenate(G), np.concatenate(T), np.concatenate(C)


def _cuts(score):
    """Shot-change flags from the per-frame change score (same rule as shot_detect.py)."""
    n = len(score); out = np.zeros(n, bool)
    for i in range(1, n):
        if score[i] <= 0.25:
            continue
        loc = np.median(score[max(1, i - 15):i + 15])
        if score[i] > 4 * loc and score[i] == score[max(1, i - 3):i + 4].max():
            out[i] = True
    return out


def load_runs(runs_js, annotations=None):
    s = open(runs_js, encoding="utf-8").read()
    d = json.loads(s[s.index("{"):].rstrip().rstrip(";"))
    ann = {}
    if annotations and os.path.exists(annotations):
        ann = json.load(open(annotations, encoding="utf-8")).get("starts", {})
    runs = []
    for r in d["runs"]:
        a = ann.get(str(r["bib"]), {})
        start = a["start"] if a.get("status") == "corrected" and "start" in a else r["push"]
        runs.append({"bib": r["bib"], "start": float(start), "cand": float(r["cand"]), "rel": r["rel"], "annotated": a.get("status"),
                     "trusted_start": r["rel"] != "weak" or a.get("status") in ("ok", "corrected"),
                     "official": r.get("official"), "name": r.get("name")})
    return runs


def near_cut(cut, pad):
    """True where a cut lies within `pad` frames."""
    if not cut.any():
        return np.zeros(len(cut), bool)
    k = np.ones(2 * pad + 1)
    return np.convolve(cut.astype(float), k, "same") > 0


class RunFeatures:
    """Fingerprints of one run's window [cand - PRE_S, cand + POST_S]."""

    def __init__(self, ix, run):
        self.bib, self.cand = run["bib"], run["cand"]
        G, self.T, self.cut = ix.frames(run["cand"] - PRE_S, run["cand"] + POST_S)
        self.F = feats(G)
        self.n = len(self.T)


def _peaks(sc, excl, n_max=N_PEAKS, s_min=S_MAYBE):
    """Up to n_max local maxima at least `excl` samples apart: (index, sub-frame shift, score, sharpness)."""
    sc2 = sc.copy(); out = []; m = len(sc)
    while len(out) < n_max:
        j = int(np.argmax(sc2)); s1 = float(sc[j])
        if sc2[j] < s_min:
            break
        if (j == 0 or sc[j] >= sc[j - 1]) and (j == m - 1 or sc[j] >= sc[j + 1]):
            d = 0.0
            if 0 < j < m - 1:
                den = sc[j - 1] - 2 * sc[j] + sc[j + 1]
                if den < -1e-9:
                    d = float(np.clip(0.5 * (sc[j - 1] - sc[j + 1]) / den, -0.5, 0.5))
            sharp = s1 - float(max(sc[max(0, j - excl)], sc[min(m - 1, j + excl)]))
            out.append((j, d, s1, sharp))
        sc2[max(0, j - excl): j + excl + 1] = -1.0
    return out


def candidates(ix, runs, src_bib, t_src, cache=None, h=H_FINE, band_s=BAND_S, expect=None, band_of=None):
    """Candidate peaks of the half second around video time t_src (run src_bib) in every run.
    expect: optional {bib: expected video time}; otherwise the run anchors (`cand`) are used.
    Returns (ref_ok, {bib: [(t, score, sharpness), ...]})."""
    src = next(r for r in runs if r["bib"] == src_bib)
    pad = (h + 0.5) / FPS
    Gr, Tr, Cr = ix.frames(t_src - pad, t_src + pad)
    L = 2 * h + 1
    if len(Gr) < L:
        return False, {}
    Fr = feats(Gr[:L]); ref_cut = bool(Cr[1:L].any())
    tau = t_src - src["cand"]
    excl = int(round(EXCL_S * FPS))
    out = {}
    for r in runs:
        if r["bib"] == src_bib:
            out[r["bib"]] = [(float(t_src), 1.0, 1.0)]
            continue
        if expect is not None and r["bib"] not in expect:
            continue
        texp = expect[r["bib"]] if expect is not None else r["cand"] + tau
        bs = band_of[r["bib"]] if band_of is not None else band_s
        t0, t1 = texp - bs - pad, texp + bs + pad
        rf = cache.get(r["bib"]) if cache is not None else None
        if rf is not None and rf.T[0] <= t0 and rf.T[-1] >= t1:
            i0, i1 = int(np.searchsorted(rf.T, t0)), int(np.searchsorted(rf.T, t1))
            Fb, Tb, Cb = rf.F[i0:i1], rf.T[i0:i1], rf.cut[i0:i1]
        else:
            Gb, Tb, Cb = ix.frames(t0, t1)
            Fb = feats(Gb) if len(Gb) else np.zeros((0, Fr.shape[1]), np.float32)
        nb = len(Tb)
        if nb < L + 2:
            continue
        S = Fr @ Fb.T
        m = nb - L + 1
        sc = np.zeros(m, np.float32)
        for k in range(L):
            sc += S[k, k:k + m]
        sc /= L
        cs = []
        for j, d, s1, sharp in _peaks(sc, excl):
            if Cb[j + 1:j + L].any():                 # a camera cut inside the matched half second
                continue
            cs.append((float(Tb[j + h] + d / FPS), round(s1, 3), round(sharp, 3)))
        if cs:
            out[r["bib"]] = cs
    return (not ref_cut), out


def resolve(cands, centers, allow0=0.25, rate=0.12, w=3.0):
    """Pick one candidate (or none) per landmark so that the offset to the other racers changes slowly.
    cands[k] = [(offset, score, sharpness), ...] for landmark k (ordered by centers[k]). Returns indices or -1."""
    K = len(cands); best, prev = {}, {}
    for k in range(K):
        for i, (d, sc, sh) in enumerate(cands[k]):
            r = (sc - 0.45) * (1.0 if sh >= 0.03 else 0.4)
            if r <= 0:
                continue
            b, bp = r, None
            for (k2, i2), v2 in best.items():
                if k2 >= k:
                    continue
                d2 = cands[k2][i2][0]
                v = v2 + r - w * max(0.0, abs(d - d2) - allow0 - rate * abs(centers[k] - centers[k2]))
                if v > b:
                    b, bp = v, (k2, i2)
            best[k, i] = b; prev[k, i] = bp
    pick = [-1] * K
    if best:
        node = max(best, key=best.get)
        while node is not None:
            pick[node[0]] = node[1]; node = prev[node]
    return pick


def hit_class(score, sharp):
    return "ok" if score >= S_OK and sharp >= P_OK else "maybe"


def course_maps(landmarks, bibs):
    """Per run: sorted (position m, video time T) pairs from confident hits. m = landmark's median elapsed time."""
    maps = {}
    for b in bibs:
        pts = []
        for lm in sorted(landmarks, key=lambda x: x["t_med"]):
            hgt = lm["hits"].get(str(b))
            if hgt and hgt["cls"] in ("ok", "src") and (not pts or (hgt["t"] > pts[-1][1] + 0.05 and lm["t_med"] > pts[-1][0] + 0.05)):
                pts.append((lm["t_med"], hgt["t"]))
        maps[b] = pts
    return maps


def _interp(x, xs, ys):
    """Piecewise linear with slope 1 outside the known range."""
    if x <= xs[0]:
        return ys[0] + (x - xs[0])
    if x >= xs[-1]:
        return ys[-1] + (x - xs[-1])
    return float(np.interp(x, xs, ys))


def locate_moment(ix, runs, landmarks, src_bib, t_src, band_s=1.2):
    """A hand-picked moment: find the same place in every run, searching +/- band_s around the time
    predicted from each run's landmarks. Returns {"m": course position, "hits": {bib: {...}}}."""
    bibs = [r["bib"] for r in runs]
    maps = course_maps(landmarks, bibs)
    src_map = maps.get(src_bib, [])
    if len(src_map) < 2:
        return {"m": None, "hits": {str(src_bib): {"t": round(t_src, 3), "score": 1.0, "sharp": 1.0, "cls": "src"}},
                "note": "source run has too few landmarks"}
    m = _interp(t_src, [p[1] for p in src_map], [p[0] for p in src_map])
    expect, band_of = {}, {}
    for b in bibs:
        pts = maps[b]
        if b == src_bib or len(pts) < 2:
            continue
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        if m > xs[-1] + 6 or m < xs[0] - 12:          # far outside what this run shows (did not finish)
            continue
        expect[b] = _interp(m, xs, ys)
        gap = min(abs(m - x) for x in xs)
        band_of[b] = band_s + min(1.5, 0.15 * gap)    # wider when the nearest landmark is far away
    ref_ok, cs = candidates(ix, runs, src_bib, t_src, expect=expect, band_of=band_of)
    hits = {str(src_bib): {"t": round(float(t_src), 3), "score": 1.0, "sharp": 1.0, "cls": "src"}}
    for b, lst in cs.items():
        if b == src_bib:
            continue
        t, sc, sh = max(lst, key=lambda c: c[1] - 0.15 * abs(c[0] - expect[b]))
        hits[str(b)] = {"t": round(t, 3), "score": sc, "sharp": sh, "cls": hit_class(sc, sh) if ref_ok else "maybe"}
    return {"m": round(m, 2), "hits": hits, "ref_cut": not ref_ok}


# ---------------------------------------------------------------------------------------------
# discovery
# ---------------------------------------------------------------------------------------------
def pair_match(Fa_sub, ia, Fb, band, h=2, excl=21):
    """Coarse match of every 3rd frame of run a against run b (windowed over +/- h samples of 0.1 s)."""
    S = Fa_sub @ Fb.T
    na, nb = S.shape
    W = np.full_like(S, -1.0)
    acc = np.zeros((na - 2 * h, nb - 6 * h), np.float32)
    for k in range(-h, h + 1):
        acc += S[h + k: na - h + k, 3 * h + 3 * k: nb - 3 * h + 3 * k]
    W[h: na - h, 3 * h: nb - 3 * h] = acc / (2 * h + 1)
    offs = np.arange(-band, band + 1)
    J = ia[:, None] + offs[None, :]
    valid = (J >= 0) & (J < nb)
    rows = np.arange(na)[:, None]
    Wb = np.where(valid, W[rows, np.clip(J, 0, nb - 1)], -1.0)
    k1 = Wb.argmax(1); s1 = Wb[np.arange(na), k1]
    far = np.abs(offs[None, :] - offs[k1][:, None]) > excl
    s2 = np.where(far, Wb, -1.0).max(1)
    return (ia + offs[k1]).astype(np.int32), s1.astype(np.float32), (s1 - s2).astype(np.float32)


def discover(ix, runs, min_cov=8, max_n=40, log=print):
    t0 = time.time()
    RF = {r["bib"]: RunFeatures(ix, r) for r in runs}
    bibs = [r["bib"] for r in runs]
    n = min(rf.n for rf in RF.values())
    for rf in RF.values():                       # same length for all runs (index-aligned windows)
        rf.F, rf.T, rf.cut, rf.n = rf.F[:n], rf.T[:n], rf.cut[:n], n
    ia = np.arange(0, n, 3); na = len(ia)
    band = int(round(BAND_S * FPS))
    log(f"features: {len(bibs)} runs x {n} frames in {time.time() - t0:.0f}s")
    J, S1, MG = {}, {}, {}
    for a in bibs:
        Fa = RF[a].F[ia]
        for b in bibs:
            if a != b:
                J[a, b], S1[a, b], MG[a, b] = pair_match(Fa, ia, RF[b].F, band)
    log(f"all-pairs coarse matching done in {time.time() - t0:.0f}s")
    # confident + cycle-consistent hits
    cutpad = {b: near_cut(RF[b].cut, 9) for b in bibs}
    good = {}
    for a in bibs:
        for b in bibs:
            if a == b:
                continue
            j = J[a, b]
            back = J[b, a][np.clip(np.round(j / 3).astype(int), 0, na - 1)]
            ok = (S1[a, b] >= S_OK) & (MG[a, b] >= M_OK) & (np.abs(back - ia) <= 10)
            ok &= ~cutpad[a][ia] & ~cutpad[b][np.clip(j, 0, n - 1)]
            good[a, b] = ok
    cov = {a: sum(good[a, b].astype(int) for b in bibs if b != a) for a in bibs}
    allcov = np.concatenate([cov[a] for a in bibs])
    log("coverage of candidates (other runs with a confident hit): "
        + ", ".join(f"p{p}={np.percentile(allcov, p):.0f}" for p in (50, 75, 90, 99)) + f", max={allcov.max()}")
    # greedy selection
    sep = int(round(SEP_S * FPS))
    claimed = {b: np.zeros(n, bool) for b in bibs}
    picked = []
    while len(picked) < max_n:
        best = (-1, -1.0, None, None)
        for a in bibs:
            free_a = ~claimed[a][ia]
            eff = np.zeros(na, np.int32); msum = np.zeros(na, np.float32)
            for b in bibs:
                if b == a:
                    continue
                g = good[a, b] & ~claimed[b][np.clip(J[a, b], 0, n - 1)]
                eff += g; msum += np.where(g, MG[a, b], 0)
            eff = np.where(free_a, eff, -1)
            i = int(np.argmax(eff + 1e-3 * msum))
            if (eff[i], msum[i]) > (best[0], best[1]):
                best = (int(eff[i]), float(msum[i]), a, i)
        ecov, _, a, i = best
        if ecov + 1 < min_cov:
            break
        fa = int(ia[i])
        claimed[a][max(0, fa - sep): fa + sep + 1] = True
        members = [a]
        for b in bibs:
            if b != a and good[a, b][i] and not claimed[b][min(n - 1, int(J[a, b][i]))]:
                jb = int(J[a, b][i]); claimed[b][max(0, jb - sep): jb + sep + 1] = True; members.append(b)
        picked.append({"src_bib": a, "t_src": float(RF[a].T[fa]), "coarse_cov": len(members)})
    log(f"picked {len(picked)} landmarks in {time.time() - t0:.0f}s")
    return picked, RF


def build(ix, runs, picked, RF, extra=()):
    """Fine localisation of the picked landmarks + consistency per run."""
    allruns = list(runs) + list(extra)
    cache = dict(RF)
    for r in extra:
        cache[r["bib"]] = RunFeatures(ix, r)
    cand_of = {r["bib"]: r["cand"] for r in allruns}
    raw = []
    for p in picked:
        ref_ok, cs = candidates(ix, allruns, p["src_bib"], p["t_src"], cache=cache)
        if ref_ok:
            raw.append({"src_bib": p["src_bib"], "t_src": p["t_src"], "cs": cs})
    # centres: median anchor-relative time of the best candidate
    for lm in raw:
        lm["c"] = float(np.median([max(c, key=lambda x: x[1])[0] - cand_of[b] for b, c in lm["cs"].items() if b in cand_of]))
    raw.sort(key=lambda x: x["c"])
    for _ in range(2):
        chosen = {}
        for r in allruns:
            b = r["bib"]
            cl = [[(t - cand_of[b] - lm["c"], sc, sh) for (t, sc, sh) in lm["cs"].get(b, [])] for lm in raw]
            chosen[b] = resolve(cl, [lm["c"] for lm in raw])
        for k, lm in enumerate(raw):                      # re-centre on the consistent hits
            v = [lm["cs"][b][chosen[b][k]][0] - cand_of[b] for b in chosen if b != 99 and chosen[b][k] >= 0]
            if v:
                lm["c"] = float(np.median(v))
    start = {r["bib"]: r["start"] for r in allruns}; trusted = {r["bib"]: r["trusted_start"] for r in allruns}
    lms = []
    for k, lm in enumerate(raw):
        hits = {}
        for b in chosen:
            i = chosen[b][k]
            if i < 0:
                continue
            t, sc, sh = lm["cs"][b][i]
            hits[str(b)] = {"t": round(t, 3), "score": sc, "sharp": sh, "cls": "src" if b == lm["src_bib"] else hit_class(sc, sh)}
        el = [h["t"] - start[int(b)] for b, h in hits.items() if int(b) != 99 and trusted[int(b)] and h["cls"] in ("ok", "src")]
        if len(el) < 3:
            continue
        lms.append({"src_bib": lm["src_bib"], "t_src": round(lm["t_src"], 3), "t_med": round(float(np.median(el)), 2),
                    "n_ok": sum(1 for b, h in hits.items() if int(b) != 99 and h["cls"] in ("ok", "src")),
                    "n_maybe": sum(1 for b, h in hits.items() if int(b) != 99 and h["cls"] == "maybe"), "hits": hits})
    lms.sort(key=lambda x: x["t_med"])
    return lms


def set_tmed(lms, runs):
    """t_med = median elapsed time at the landmark over runs with a trusted start; drops landmarks with < 3 such runs."""
    start = {r["bib"]: r["start"] for r in runs}; trusted = {r["bib"]: r["trusted_start"] for r in runs}
    out = []
    for lm in lms:
        el = [h["t"] - start[int(b)] for b, h in lm["hits"].items() if int(b) in start and trusted[int(b)] and h["cls"] in ("ok", "src")]
        if len(el) >= 3:
            lm["t_med"] = round(float(np.median(el)), 2); out.append(lm)
    out.sort(key=lambda x: x["t_med"])
    return out


def timing_noise(lms, cand):
    """Rough timing error (s) of each landmark: how far a run's hit sits from the straight line between
    its neighbouring landmarks (robust spread, corrected for the neighbours' own noise)."""
    centre = {lm["id"]: float(np.median([h["t"] - cand[int(b)] for b, h in lm["hits"].items() if int(b) in cand and h["cls"] in ("ok", "src")]))
              for lm in lms}
    res = {lm["id"]: [] for lm in lms}
    for b in cand:
        pts = [(lm["id"], lm["t_med"], lm["hits"][str(b)]["t"] - cand[b] - centre[lm["id"]]) for lm in lms
               if str(b) in lm["hits"] and lm["hits"][str(b)]["cls"] in ("ok", "src")]
        for i in range(1, len(pts) - 1):
            (_, m0, d0), (k, m1, d1), (_, m2, d2) = pts[i - 1], pts[i], pts[i + 1]
            if 1 <= m2 - m0 <= 14:
                w = (m1 - m0) / (m2 - m0)
                res[k].append((d1 - ((1 - w) * d0 + w * d2)) / math.sqrt(1 + w * w + (1 - w) ** 2))
    allr = np.abs(np.concatenate([np.array(v) for v in res.values() if v]))
    return ({k: (round(float(1.4826 * np.median(np.abs(v))), 2) if len(v) >= 5 else None) for k, v in res.items()},
            round(float(1.4826 * np.median(allr)), 2))


def suggest_starts(lms, runs):
    """Start time implied by the first landmarks of a run (assuming a typical racer's pace up to there)."""
    out = {}
    for r in runs:
        b = str(r["bib"])
        pts = [(lm["t_med"], lm["hits"][b]["t"], lm.get("id", "")) for lm in lms if b in lm["hits"] and lm["hits"][b]["cls"] in ("ok", "src")]
        if not pts:
            continue
        first = pts[0][0]
        use = [p for p in pts if p[0] <= first + 10][:3]
        out[b] = {"t": round(float(np.median([t - m for m, t, _ in use])), 2), "pm": round(0.15 + 0.02 * first, 2), "from": use[0][2]}
    return out


def main():
    mode, d, runs_js, out = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
    assert mode == "discover"

    def opt(name, default=None):
        return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default

    data_dir = os.path.join(os.path.dirname(os.path.abspath(runs_js)), "..", "..", "analysis", "data")
    runs = load_runs(runs_js, os.path.join(data_dir, "sg_start_annotations.json"))
    ix = FrameIndex(d)
    if opt("--picked"):                           # reuse an earlier selection (skips the all-pairs stage)
        picked = [{"src_bib": x["src_bib"], "t_src": x["t_src"]} for x in json.load(open(opt("--picked")))["picked"]]
        RF = {r["bib"]: RunFeatures(ix, r) for r in runs}
    else:
        picked, RF = discover(ix, runs)
    extra = []
    if opt("--replay"):                           # the winner's full replay at the end of the show (validation only)
        t = float(opt("--replay"))
        extra = [{"bib": 99, "start": t, "cand": t, "rel": "replay", "trusted_start": False, "official": None, "name": "replay"}]
    lms = build(ix, runs, picked, RF, extra)
    lms = [lm for lm in lms if lm["t_med"] <= float(opt("--t-max", 69.5))]
    # A hand-set start that is seconds away from what the landmarks imply is not used for the medians.
    # (Seen on 2026-11-16: for three runs the broadcast showed the start as a delayed replay, 14-21 s late.)
    conflicts = {}
    sug0 = suggest_starts(lms, runs)
    for r in runs:
        s0 = sug0.get(str(r["bib"]))
        if r["annotated"] == "corrected" and s0 and abs(r["start"] - s0["t"]) > max(3.0, 4 * s0["pm"]):
            conflicts[str(r["bib"])] = {"annotated": round(r["start"], 3), "landmarks": s0["t"], "diff": round(r["start"] - s0["t"], 2)}
            r["trusted_start"] = False
    if conflicts:
        lms = set_tmed(lms, runs)
        print("start annotations that contradict the landmarks (not used for medians):", conflicts)
    names = {}
    if os.path.exists(os.path.join(data_dir, "sg_landmark_names.json")):
        names = json.load(open(os.path.join(data_dir, "sg_landmark_names.json"), encoding="utf-8"))["names"]
    rep = []
    for k, lm in enumerate(lms, 1):
        lm["id"] = f"L{k:02d}"
        lm["name"] = next((v for k, v in names.items() if k.startswith(f"b{lm['src_bib']}@")
                           and abs(float(k.split("@")[1]) - lm["t_src"]) < 0.3), "")
        h6, h99 = lm["hits"].get("6"), lm["hits"].pop("99", None)
        if h6 and h99 and h6["cls"] in ("ok", "src") and h99["cls"] in ("ok", "src"):
            rep.append(h99["t"] - h6["t"])
    noise, noise_all = timing_noise(lms, {r["bib"]: r["cand"] for r in runs})
    for lm in lms:
        lm["noise"] = noise[lm["id"]]
    res = {"generated": time.strftime("%Y-%m-%d"), "noise_all": noise_all,
           "params": {"h_fine": H_FINE, "band_s": BAND_S, "excl_s": EXCL_S, "sep_s": SEP_S, "s_ok": S_OK, "p_ok": P_OK, "s_maybe": S_MAYBE},
           "picked": picked, "landmarks": lms, "starts": suggest_starts(lms, runs), "start_conflicts": conflicts}
    if rep:
        res["replay_check"] = {"n": len(rep), "std_s": round(float(np.std(rep)), 3)}
        print(f"replay check: {len(rep)} landmarks, std {np.std(rep):.3f} s")
    json.dump(res, open(out + ".json", "w"), ensure_ascii=False, indent=0)
    if opt("--js"):
        open(opt("--js"), "w", encoding="utf-8").write("window.SG_LM = " + json.dumps(res, ensure_ascii=False, separators=(",", ":")) + ";\n")
    print(f"timing noise per hit (robust): {noise_all} s")
    print("id    t_med  src  ok maybe noise  name")
    for lm in lms:
        print(f"{lm['id']}  {lm['t_med']:6.2f}  b{lm['src_bib']:<2d}  {lm['n_ok']:2d}  {lm['n_maybe']:2d}   {lm['noise'] if lm['noise'] is not None else '  - '}  {lm['name']}")
    print("wrote", out + ".json", opt("--js") or "")


if __name__ == "__main__":
    main()
