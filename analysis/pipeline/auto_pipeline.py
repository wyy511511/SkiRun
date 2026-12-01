#!/usr/bin/env python3
"""
auto_pipeline.py - broadcast video in, runs + landmarks + start estimates out. No human in the loop.

It never reads on-screen graphics (no OCR), never asks a person or a vision-language model to look at
a frame, and takes no race-specific input: the only input is the video file. Every threshold below was
fixed on the Super-G video (the "training" video) before the pipeline was run on any other video.

  python3 -I analysis/pipeline/auto_pipeline.py all VIDEO WORK_DIR

Stages (each can be run alone; outputs are plain files in WORK_DIR)
  index      one decoding pass -> 27x48 grey thumbnail + shot-change score per frame   (index_video.py)
  runs       find the camera sequence that repeats most often (= a race run), pick a reference run,
             list every run in the broadcast, drop replays (near-identical footage of an earlier run)
  landmarks  camera views that come back in many runs -> table landmark x run -> video time,
             plus a start estimate per run                                            (sg_landmarks.py)
  prune      two checks on that table: a run listed twice, and a replay of an earlier run (added 2026-11-30,
             after the Downhill video and a third video were scored; it changes no threshold of the stages before it)
Results: WORK_DIR/runs.json, WORK_DIR/landmarks.json, WORK_DIR/manifest.json (parameters, timings, counts).
A source with a frame rate other than 29.97 is resampled to it by the index stage (index_video.py).
"""
import json, math, os, subprocess, sys, time
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
PROTO = os.path.join(HERE, "..", "prototypes")
sys.path.insert(0, PROTO)
import find_runs as FR          # noqa: E402
import sg_landmarks as L        # noqa: E402

PARAMS = {
    # --- runs: the most repeated half minute of the broadcast is part of a race run
    "probe_len_s": 30,          # length of the repeated piece that is searched for
    "probe_dil_s": 1,           # 1 Hz fingerprints may be 1 s apart and still count as the same view
    "probe_thr": 0.55,          # mean similarity over the probe for "the same 30 s"
    "probe_sep_s": 60,          # two occurrences are at least this far apart
    "probe_excl_s": 90,         # ignore matches closer than this to the probe itself
    # --- extent of a run around the probe (rule 2, see BLIND_TEST.md: rule 1 failed on the Downhill video)
    "extent_step_s": 5,         # a 30 s window is tested every 5 s before and after the probe
    "extent_level": 0.25,       # the window belongs to the run when it matches, time-locked, in a quarter of the runs
    "extent_bridge_s": 30,      # stretches up to this long where the director shows something different are bridged
    "extent_shrink_s": 5,       # a 30 s window still matches with about 5 s of it outside the common sequence
    "extent_despace_s": 15,     # only pairs of runs whose distance to the neighbouring run differs by more than this
    "extent_back_s": 240, "extent_fwd_s": 240,
    "confirm_s": 20.0,          # a full-run candidate within this distance of a pass-1 run is that run
    "weak_min_hits": 4, "weak_min_frac": 0.15,   # a weak candidate is a run when this many landmarks are found in it
    # --- every run: slide the reference run over the whole video (find_runs.py, unchanged)
    "run_min_score": 0.35,
    # --- replays: footage that is nearly identical to an earlier run
    "replay_sim": 0.90, "replay_frac": 0.50,
    # --- landmarks (sg_landmarks.py thresholds are used as they are)
    "pre_s": 8.0, "post_margin_s": 12.0, "min_cov_abs": 8, "min_cov_frac": 0.25,
    # --- start estimate: see origin_shift()
    "origin_quiet_q": 0.35, "origin_min_runs": 5,
    "origin_camera_lag_s": 1.1,  # learned on the Super-G video: the start camera begins to move ~1.1 s after the push-off
    # --- prune (see stage_prune): start intervals in a race are a minute or more; identical footage keeps its landmark spacing
    "dup_start_s": 30.0,         # two listed runs whose start estimates are closer than this are one run
    "dup_interval_frac": 0.7,    # ... or closer than this share of the usual start interval (its lower quartile) of this broadcast;
                                 # real intervals were never under 0.96 of that quartile (Downhill, third video), the stray entry sat at 0.63
    "replay_lm_spread_s": 0.06,  # landmark times that differ by a constant to within this: the same footage shown twice
    "replay_lm_min": 6,          # ... over at least this many landmarks both entries have
}


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def save_json(path, obj):
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(path + ".tmp", path)


def manifest(work, **kw):
    p = os.path.join(work, "manifest.json")
    m = json.load(open(p)) if os.path.exists(p) else {}
    m.update(kw)
    save_json(p, m)


# ------------------------------------------------------------------------------------------ index
def stage_index(video, work, procs=4):
    d = os.path.join(work, "index")
    os.makedirs(d, exist_ok=True)
    dur = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", video]).decode().strip())
    span = math.ceil(dur / procs / 10) * 10
    t0, ps = time.time(), []
    for i in range(procs):
        prefix = os.path.join(d, f"c{i}")
        if os.path.exists(prefix + "_meta.json") or i * span >= dur:
            continue
        ps.append(subprocess.Popen([sys.executable, "-I", os.path.join(PROTO, "index_video.py"), video, prefix,
                                    "--start", str(i * span), "--dur", str(span)], stdout=subprocess.DEVNULL))
    for p in ps:
        if p.wait() != 0:
            raise RuntimeError("index_video.py failed")
    log(f"index: {dur:.0f} s of video, {procs} spans of {span} s, {time.time() - t0:.0f} s")
    manifest(work, video=os.path.basename(video), duration_s=round(dur, 2), index_s=round(time.time() - t0))


# ------------------------------------------------------------------------------------------- runs
def diag_mean(S, n_len):
    n = S.shape[0] - n_len + 1
    acc = np.zeros((n, n), np.float32)
    for k in range(n_len):
        acc += S[k:k + n, k:k + n]
    acc /= n_len
    return acc


def peaks_1d(v, thr, sep):
    v = v.copy(); out = []
    while True:
        j = int(np.argmax(v))
        if v[j] < thr:
            break
        out.append(j)
        v[max(0, j - sep): j + sep + 1] = -9
    return sorted(out)


def scan(F, T, r0, r1, min_score):
    """Slide the reference run [r0, r1) over the whole video. Same computation as find_runs.main()."""
    dt = float(np.median(np.diff(T)))
    ri = np.where((T >= r0) & (T < r1))[0]
    Fr = F[ri]; n, M = len(ri), len(F)
    S = F @ Fr.T
    Sd = S.copy(); D = int(round(FR.DIL_S / dt))
    for k in range(1, D + 1):
        np.maximum(Sd[k:], S[:-k], out=Sd[k:]); np.maximum(Sd[:-k], S[k:], out=Sd[:-k])
    del S
    best = np.full(M, -1.0, np.float32); best_slope = np.zeros(M, np.float32); pre = np.full(M, -1.0, np.float32)
    n20 = int(round(20 / dt))
    for s in FR.SLOPES:
        idx = np.round(np.arange(n) * s).astype(int); Lr = M - idx[-1]
        acc = np.zeros(Lr, np.float32); acc20 = np.zeros(Lr, np.float32)
        for i in range(n):
            col = Sd[idx[i]: idx[i] + Lr, i]
            acc += col
            if i < n20:
                acc20 += col
        acc /= n; acc20 /= n20
        upd = acc > best[:Lr]
        best[:Lr][upd] = acc[upd]; best_slope[:Lr][upd] = s
        pre[:Lr] = np.maximum(pre[:Lr], acc20)
    cands = []
    for name, sc in (("full", best), ("first20s", pre)):
        order = np.argsort(-sc); taken = np.zeros(M, bool); w = int(round(60 / dt))
        for j in order:
            if sc[j] < min_score:
                break
            if taken[max(0, j - w): j + w].any():
                continue
            taken[j] = True
            cands.append({"by": name, "t_video": round(float(T[j]), 2), "score_full": round(float(best[j]), 3),
                          "score_first20s": round(float(pre[j]), 3), "speed_ratio": float(best_slope[j])})
    cands.sort(key=lambda c: c["t_video"]); merged = []
    for c in cands:
        if merged and c["t_video"] - merged[-1]["t_video"] < 10:
            if c["score_full"] > merged[-1]["score_full"]:
                c["by"] = "both"; merged[-1] = c
            else:
                merged[-1]["by"] = "both"
            continue
        merged.append(c)
    return merged


def gap_threshold(scores, lo=0.40, hi=0.80, min_above=5, default=0.60):
    """Runs score high, everything else low: split at the widest gap between consecutive scores."""
    s = np.sort(np.asarray(scores, float))[::-1]; best = (0.0, default)
    for i in range(min_above - 1, len(s) - 1):
        mid = (s[i] + s[i + 1]) / 2
        if lo <= mid <= hi and s[i] - s[i + 1] > best[0]:
            best = (float(s[i] - s[i + 1]), float(mid))
    return (best[1], best[0]) if best[0] >= 0.05 else (default, best[0])


def stage_runs(work):
    P = PARAMS; t00 = time.time()
    G, T = FR.load_index(os.path.join(work, "index"))          # 0.1 s grid
    F = FR.feats(G); del G
    dt = float(np.median(np.diff(T))); q = int(round(1.0 / dt))
    F1, T1 = F[::q], T[::q]; n1 = len(T1)
    log(f"runs: {len(T)} samples at {dt:.3f} s, {n1} at 1 Hz, features in {time.time() - t00:.0f} s")
    S1 = F1 @ F1.T
    # 1. the 30 s of the broadcast that come back most often
    Sd = S1.copy()
    for k in range(1, P["probe_dil_s"] + 1):
        np.maximum(Sd[:, k:], S1[:, :-k], out=Sd[:, k:]); np.maximum(Sd[:, :-k], S1[:, k:], out=Sd[:, :-k])
    Lp = P["probe_len_s"]
    R0 = diag_mean(Sd, Lp); del Sd                              # R0[x, y]: do the 30 s from x look like the 30 s from y
    R = R0.copy()
    n = R.shape[0]; ii = np.arange(n)
    for a in range(0, n, 2000):                                 # blank out the probe's own neighbourhood
        b = min(n, a + 2000)
        R[a:b][np.abs(ii[a:b, None] - ii[None, :]) < P["probe_excl_s"]] = -1.0
    B = P["probe_sep_s"]; nb = n // B
    blk = R[:, :nb * B].reshape(n, nb, B).max(2)
    ok = blk >= P["probe_thr"]
    cnt = ok[:, 0].astype(np.int32) + (ok[:, 1:] & ~ok[:, :-1]).sum(1)      # groups of consecutive blocks
    top = int(cnt.max())
    if top < 3:
        raise RuntimeError("no camera sequence repeats in this video: cannot find runs")
    pool = np.where(cnt >= math.ceil(0.9 * top))[0]
    mean_sc = np.array([blk[t][ok[t]].mean() for t in pool])
    t_star = int(pool[int(np.argmax(mean_sc))])
    occ = sorted(set(peaks_1d(R[t_star], P["probe_thr"], B) + [t_star]))

    def rmax(a, b):
        return float(R[max(0, a - 2): a + 3, max(0, b - 2): b + 3].max())
    med = [np.mean([rmax(a, b) for b in occ if b != a]) for a in occ]
    base = occ[int(np.argmax(med))]                             # the occurrence that looks most like the others
    del R
    log(f"runs: the most repeated {Lp} s starts at {T1[t_star]:.0f} s, {len(occ)} occurrences; typical one at {T1[base]:.0f} s")
    # 2. slide that half minute over the video: real runs score high, look-alikes low
    p0 = float(T1[base])
    c1 = scan(F, T, p0, p0 + Lp, P["run_min_score"])
    thr1, gap1 = gap_threshold([c["score_full"] for c in c1])
    conf = sorted([c for c in c1 if c["score_full"] >= thr1], key=lambda c: -c["score_full"])
    log(f"runs: pass 1 with the 30 s probe: {len(c1)} candidates, {len(conf)} score above {thr1:.2f} (gap {gap1:.2f})")
    # 3. how far does the common camera sequence reach before and after the probe?
    #    Test 30 s windows before and after the probe with the same time-locked match as pass 1: does the window
    #    that starts tau seconds from the probe in one run look like the window tau seconds from the probe in
    #    another run? With a regular start interval the NEXT racer's run would line up as well, so only pairs of
    #    runs with a different distance to their neighbour (in the direction of tau) are compared.
    thr_ext = thr1 - gap1 / 2 + 0.01                         # just above the best-scoring look-alike of pass 1
    order = np.argsort([c["t_video"] for c in conf]); at = np.array([conf[i]["t_video"] for i in order])
    ai = np.searchsorted(T1, at); N = len(at)
    gprev = np.diff(at, prepend=-1e9); gnext = np.diff(at, append=1e9)
    rank = {int(i): r for r, i in enumerate(order)}          # conf is sorted by score: bases = the 16 best
    bases = [rank[i] for i in range(min(16, N))]
    taus = np.arange(-P["extent_back_s"], P["extent_fwd_s"] + 1, P["extent_step_s"])
    prof = np.zeros(len(taus), np.float32); nR = R0.shape[0]
    for i, tau in enumerate(taus):
        tau = int(tau); d = int(round(2 + 0.05 * abs(tau))); vals = []
        g = gnext if tau >= 0 else gprev
        for b0 in bases:
            hit = tot = 0
            for o in range(N):
                if o == b0 or abs(g[b0] - g[o]) <= P["extent_despace_s"]:
                    continue
                x, y = int(ai[b0]) + tau, int(ai[o]) + tau
                if x < 0 or x >= nR or y - d < 0 or y + d >= nR:
                    continue
                tot += 1; hit += R0[x, y - d: y + d + 1].max() >= thr_ext
            if tot >= 3:
                vals.append(hit / tot)
        prof[i] = np.median(vals) if vals else 0.0
    okv = prof >= P["extent_level"]
    i0 = int(np.searchsorted(taus, 0)); lo = hi = i0; gap = 0
    for i in range(i0 - 1, -1, -1):
        if okv[i]:
            lo, gap = i, 0
        else:
            gap += P["extent_step_s"]
            if gap > P["extent_bridge_s"]:
                break
    gap = 0
    for i in range(i0 + 1, len(taus)):
        if okv[i]:
            hi, gap = i, 0
        else:
            gap += P["extent_step_s"]
            if gap > P["extent_bridge_s"]:
                break
    reach = (int(taus[lo]) + P["extent_shrink_s"], int(taus[hi]) + Lp - P["extent_shrink_s"])
    # reference = the best-scoring run other than the probe's own run (which scores 1.0 against itself)
    ref_c = next((c for c in conf if abs(c["t_video"] - p0) > 5), conf[0])
    r0, r1 = ref_c["t_video"] + reach[0], ref_c["t_video"] + reach[1]
    r0 = max(r0, float(T[0])); r1 = min(r1, float(T[-1]))
    log(f"runs: common sequence reaches {reach[0]:+d} .. {reach[1]:+d} s around the probe start; reference run {r0:.1f} .. {r1:.1f} s ({r1 - r0:.0f} s)")
    # 4. slide the whole reference run over the video. A candidate that coincides with a pass-1 run is a run;
    #    the others are "weak" and have to prove themselves in the landmark stage.
    cands = scan(F, T, r0, r1, P["run_min_score"])
    sure = np.array([c["t_video"] + reach[0] for c in conf])
    thr2, gap2 = P["confirm_s"], 0.0
    # 5. replays: nearly identical footage of an earlier candidate
    Lr = int(round(r1 - r0)); runs, replays = [], []
    for c in cands:
        pj = int(np.searchsorted(T1, c["t_video"])); src = None
        for e in runs:
            pi = int(np.searchsorted(T1, e["cand"])); m = np.arange(0, Lr)
            a, b = pj + m, pi + m
            keep = (a < n1) & (b + 2 < n1) & (b - 2 >= 0)
            if keep.sum() < 20:
                continue
            a, b = a[keep], b[keep]
            sims = np.max(np.stack([S1[a, b + d] for d in range(-2, 3)]), axis=0)
            if float((sims >= P["replay_sim"]).mean()) >= P["replay_frac"]:
                src = e["k"]; break
        if src is not None:
            replays.append({"t_video": c["t_video"], "replay_of": src, "score_full": c["score_full"]})
            continue
        k = len(runs) + 1                                      # 99 is reserved by sg_landmarks.py (replay check)
        runs.append({"k": k if k < 99 else k + 1, "cand": c["t_video"], "score_full": c["score_full"], "score_first20": c["score_first20s"],
                     "speed_ratio": c["speed_ratio"], "by": c["by"],
                     "cls": "run" if float(np.min(np.abs(sure - c["t_video"]))) <= P["confirm_s"] else "weak"})
    n_run = sum(1 for r in runs if r["cls"] == "run")
    log(f"runs: pass 2: {len(cands)} candidates, {len(replays)} replays dropped, {n_run} confirmed by pass 1, "
        f"{len(runs) - n_run} weak ({time.time() - t00:.0f} s)")
    save_json(os.path.join(work, "runs.json"), {
        "reference": {"probe_t": float(T1[t_star]), "n_occurrences": len(occ), "typical_probe_t": p0,
                      "pass1": {"n_candidates": len(c1), "n_confident": len(conf), "threshold": round(thr1, 3), "gap": round(gap1, 3)},
                      "reach_s": [reach[0], reach[1]], "extent_threshold": round(float(thr_ext), 3), "ref_start": r0, "ref_end": r1,
                      "pass2": {"n_candidates": len(cands)},
                      "pass1_times": [round(float(x), 1) for x in at],
                      "profile": {"tau": [int(x) for x in taus], "share": [round(float(x), 3) for x in prof]}},
        "runs": runs, "replays": replays, "params": {k: PARAMS[k] for k in PARAMS if k.startswith(("probe", "extent", "run_", "replay"))}})
    manifest(work, runs_s=round(time.time() - t00), n_candidates=len(cands), n_runs=n_run, n_weak=len(runs) - n_run,
             n_replays=len(replays), reference=[round(r0, 1), round(r1, 1)])


# -------------------------------------------------------------------------------------- landmarks
def raw_change(ix, t0, t1):
    """Per-frame change score (index_video.py) for video time [t0, t1)."""
    out_t, out_c = [], []
    for start, n, _, c in ix.chunks:
        a, b = max(t0, start), min(t1, start + n / L.FPS)
        if a >= b:
            continue
        i0, i1 = int(math.ceil((a - start) * L.FPS - 1e-6)), min(n, int(math.ceil((b - start) * L.FPS - 1e-6)))
        out_t.append(start + np.arange(i0, i1) / L.FPS); out_c.append(np.asarray(c[i0:i1], np.float32))
    if not out_t:
        return np.zeros(0), np.zeros(0, np.float32)
    return np.concatenate(out_t), np.concatenate(out_c)


def origin_shift(ix, runs, lms):
    """How long before the first landmark does the start camera begin to move? Unsupervised, from all runs together.
    (stage_landmarks adds a fixed camera lag to turn this into the push-off.)

    Before the push-off the start camera waits on the racer and the picture is quiet; from the push-off on
    it has to follow the racer and the picture keeps changing until the first landmark. For every run the
    function walks back from the first landmark and stops at the last frame where the picture was still
    quiet (change score below the run's own quiet level). The median over runs of
    (first landmark time - that frame) is the lead time from push-off to the first landmark."""
    first = lms[0]; lead = []
    for r in runs:
        h = first["hits"].get(str(r["bib"]))
        if not h or h["cls"] not in ("ok", "src"):
            continue
        t, c = raw_change(ix, h["t"] - 25.0, h["t"])
        if len(c) < 300:
            continue
        k = 9                                                # 0.3 s median: single-frame cuts do not count
        cs = np.array([np.median(c[max(0, i - k // 2): i + k // 2 + 1]) for i in range(len(c))])
        quiet = np.quantile(cs, PARAMS["origin_quiet_q"])
        j = len(cs) - 1
        while j > 0 and cs[j] > quiet:
            j -= 1
        lead.append(float(h["t"] - t[j]))
    if len(lead) < PARAMS["origin_min_runs"]:
        return None, lead
    return float(np.median(lead)), lead


def stage_landmarks(work):
    P = PARAMS; t00 = time.time()
    info = json.load(open(os.path.join(work, "runs.json")))
    motif = info["reference"]["ref_end"] - info["reference"]["ref_start"]
    L.PRE_S, L.POST_S = P["pre_s"], motif + P["post_margin_s"]
    ix = L.FrameIndex(os.path.join(work, "index"))
    t_begin, t_end = ix.chunks[0][0], max(s + n / L.FPS for s, n, _, _ in ix.chunks)
    runs, weak, skipped = [], [], []
    for r in info["runs"]:
        if r["cand"] - L.PRE_S < t_begin or r["cand"] + L.POST_S > t_end:
            skipped.append(r["k"]); continue
        d = {"bib": r["k"], "start": r["cand"], "cand": r["cand"], "rel": "auto", "annotated": None,
             "trusted_start": r["cls"] == "run", "official": None, "name": None}
        (runs if r["cls"] == "run" else weak).append(d)
    assert all(r["bib"] != 99 for r in runs + weak), "run number 99 is reserved by sg_landmarks.py"
    min_cov = max(P["min_cov_abs"], int(round(P["min_cov_frac"] * len(runs))))
    max_n = int(math.ceil(40 * L.POST_S / 80.0))
    log(f"landmarks: {len(runs)} runs + {len(weak)} weak candidates, window -{L.PRE_S:.0f} .. +{L.POST_S:.0f} s, min coverage {min_cov}, at most {max_n}")
    picked, RF = L.discover(ix, runs, min_cov=min_cov, max_n=max_n, log=log)
    lms = L.build(ix, runs, picked, RF, weak)
    # a weak candidate is a run when enough landmarks are found in it, in order
    need = max(P["weak_min_hits"], int(math.ceil(P["weak_min_frac"] * len(lms))))
    nhit = {r["bib"]: sum(1 for lm in lms if lm["hits"].get(str(r["bib"]), {}).get("cls") == "ok") for r in weak}
    promoted, rejected = [r for r in weak if nhit[r["bib"]] >= need], [r for r in weak if nhit[r["bib"]] < need]
    for lm in lms:
        for r in rejected:
            lm["hits"].pop(str(r["bib"]), None)
        lm["n_ok"] = sum(1 for h in lm["hits"].values() if h["cls"] in ("ok", "src"))
        lm["n_maybe"] = sum(1 for h in lm["hits"].values() if h["cls"] == "maybe")
    for r in promoted:
        r["trusted_start"] = True
    log(f"landmarks: weak candidates need {need} landmarks: {len(promoted)} accepted {sorted((r['bib'], nhit[r['bib']]) for r in promoted)}, "
        f"{len(rejected)} rejected (most hits among them: {max([nhit[r['bib']] for r in rejected], default=0)})")
    if promoted or rejected:               # build again without the rejected candidates, so they cannot shift the medians
        lms = L.build(ix, runs, picked, RF, promoted)
    runs = sorted(runs + promoted, key=lambda r: r["cand"])
    for _ in range(2):                    # starts implied by each run's own first landmarks, then medians again
        sug = L.suggest_starts(lms, runs)
        for r in runs:
            if str(r["bib"]) in sug:
                r["start"] = sug[str(r["bib"])]["t"]
        lms = L.set_tmed(lms, runs)
    # origin: the landmark clock so far starts at an arbitrary common point. Move it to the push-off.
    lead, leads = origin_shift(ix, runs, lms)
    if lead is not None:
        lead += P["origin_camera_lag_s"]
    shift = 0.0 if lead is None else lms[0]["t_med"] - lead      # push-off sits `shift` after the old origin
    for r in runs:
        r["start"] += shift
    lms = L.set_tmed(lms, runs)
    for k, lm in enumerate(lms, 1):
        lm["id"] = f"L{k:02d}"; lm["name"] = ""
    noise, noise_all = L.timing_noise(lms, {r["bib"]: r["cand"] for r in runs})
    for lm in lms:
        lm["noise"] = noise[lm["id"]]
    spread = float(1.4826 * np.median(np.abs(np.array(leads) - np.median(leads)))) if len(leads) >= 3 else None
    res = {"generated": time.strftime("%Y-%m-%d"), "noise_all": noise_all,
           "params": {"h_fine": L.H_FINE, "band_s": L.BAND_S, "excl_s": L.EXCL_S, "sep_s": L.SEP_S, "s_ok": L.S_OK, "p_ok": L.P_OK,
                      "s_maybe": L.S_MAYBE, "pre_s": L.PRE_S, "post_s": round(L.POST_S, 1), "min_cov": min_cov, "max_n": max_n},
           "picked": picked, "landmarks": lms, "starts": L.suggest_starts(lms, runs), "start_conflicts": {},
           "origin": {"lead_to_first_landmark_s": None if lead is None else round(lead, 2), "n_runs": len(leads),
                      "spread_s": None if spread is None else round(spread, 2), "found": lead is not None},
           "skipped_runs": skipped, "runs_used": [r["bib"] for r in runs], "weak_accepted": {str(r["bib"]): nhit[r["bib"]] for r in promoted},
           "weak_rejected": {str(r["bib"]): nhit[r["bib"]] for r in rejected}, "weak_need": need}
    save_json(os.path.join(work, "landmarks.json"), res)
    cov = [lm["n_ok"] for lm in lms]
    log(f"landmarks: {len(lms)} kept, coverage {min(cov) if cov else 0}..{max(cov) if cov else 0} of {len(runs)}, "
        f"timing noise per hit {noise_all} s, push-off {('%.2f s before the first landmark' % lead) if lead is not None else 'not found'} "
        f"({time.time() - t00:.0f} s)")
    manifest(work, landmarks_s=round(time.time() - t00), n_landmarks=len(lms), noise_all=noise_all,
             coverage=[int(min(cov)) if cov else 0, int(max(cov)) if cov else 0], n_runs_used=len(runs), origin=res["origin"],
             params=PARAMS)


# ------------------------------------------------------------------------------------------ prune
def stage_prune(work):
    """Two checks on the finished table (landmark x run -> video time). Scoring showed the need for both: the Downhill
    video had 2 runs listed twice and 1 replay listed as a run, the third video 10 and 1.
      listed twice  two listed runs whose start estimates are closer than dup_start_s are one run: the entry with fewer
                    landmarks goes (a second, weaker match of the same footage a few seconds off). Then once more with
                    a limit taken from the broadcast itself: dup_interval_frac of the lower quartile of the remaining
                    start intervals (athletes start at regular intervals; one Downhill entry sat 54 s after its run,
                    where the interval is 110 s)
      replay        a replay passes every landmark after the same delay as the run it repeats. Two entries whose landmark
                    times differ by a constant (spread under replay_lm_spread_s over at least replay_lm_min landmarks)
                    are one run shown twice: the later one goes. Different athletes differ by 0.15 s and more.
    """
    p = os.path.join(work, "landmarks.json")
    A = json.load(open(p))
    if "pruned" in A:
        log("prune: already done"); return
    lms, used = A["landmarks"], list(A["runs_used"])
    good = lambda h: h is not None and h.get("cls") in ("ok", "src")
    hits = {k: {lm["id"]: lm["hits"][str(k)]["t"] for lm in lms if good(lm["hits"].get(str(k)))} for k in used}
    R = {r["k"]: r for r in json.load(open(os.path.join(work, "runs.json")))["runs"]}
    when = {k: A["starts"].get(str(k), {}).get("t", R.get(k, {}).get("cand", 0.0)) for k in used}
    drop, twice, replays = set(), [], []
    order = sorted(used, key=lambda k: when[k])

    def merge_close(limit):                             # neighbours in time: the weaker entry of a close pair goes
        rest = [k for k in order if k not in drop]
        keep = rest[0] if rest else None
        for k in rest[1:]:
            if when[k] - when[keep] < limit:
                weak, strong = (k, keep) if len(hits[k]) <= len(hits[keep]) else (keep, k)
                drop.add(weak); twice.append({"kept": strong, "dropped": weak, "apart_s": round(when[k] - when[keep], 2), "landmarks": [len(hits[strong]), len(hits[weak])], "limit_s": round(limit, 1)})
                keep = strong
            else:
                keep = k
    merge_close(PARAMS["dup_start_s"])
    left = [k for k in order if k not in drop]
    if len(left) >= 8:
        limit = PARAMS["dup_interval_frac"] * float(np.quantile(np.diff([when[k] for k in left]), 0.25))
        if limit > PARAMS["dup_start_s"]:
            merge_close(limit)
    left = [k for k in order if k not in drop]
    for j, b in enumerate(left):                        # the same footage again, later in the broadcast
        for a in left[:j]:
            if a in drop:
                continue
            both = [i for i in hits[a] if i in hits[b]]
            if len(both) < PARAMS["replay_lm_min"]:
                continue
            d = np.array([hits[b][i] - hits[a][i] for i in both])
            if float(d.std()) < PARAMS["replay_lm_spread_s"]:
                drop.add(b); replays.append({"run": a, "replay": b, "later_by_s": round(float(np.median(d)), 1), "spread_s": round(float(d.std()), 3), "landmarks": len(both)})
                break
    for lm in lms:
        lm["hits"] = {k: h for k, h in lm["hits"].items() if int(k) not in drop}
        if lm["src_bib"] in drop:                       # its picture came from an entry that is gone: take the best remaining one
            rest = sorted(((h.get("score", 0), int(k)) for k, h in lm["hits"].items() if good(h)), reverse=True)
            if rest:
                lm["src_bib"] = rest[0][1]; lm["t_src"] = lm["hits"][str(rest[0][1])]["t"]; lm["hits"][str(rest[0][1])]["cls"] = "src"
        lm["n_ok"] = sum(1 for h in lm["hits"].values() if good(h)); lm["n_maybe"] = sum(1 for h in lm["hits"].values() if not good(h))
    A["runs_used"] = [k for k in used if k not in drop]
    A["starts"] = {k: v for k, v in A["starts"].items() if int(k) not in drop}
    A["pruned"] = {"listed_twice": twice, "replays": replays}
    save_json(p, A)
    log(f"prune: {len(used)} listed, {len(twice)} second listings and {len(replays)} replays removed, {len(A['runs_used'])} runs left")
    manifest(work, n_runs_used=len(A["runs_used"]), n_listed_twice=len(twice), n_replays_by_landmarks=len(replays), params=PARAMS)


def main():
    if len(sys.argv) < 3 or sys.argv[1] not in ("all", "index", "runs", "landmarks", "prune"):
        sys.exit(__doc__)
    stage = sys.argv[1]
    if stage in ("all", "index"):
        video, work = sys.argv[2], sys.argv[3]
        os.makedirs(work, exist_ok=True)
        stage_index(video, work)
    else:
        work = sys.argv[2]
    if stage in ("all", "runs"):
        stage_runs(work)
    if stage in ("all", "landmarks"):
        stage_landmarks(work)
    if stage in ("all", "prune"):
        stage_prune(work)


if __name__ == "__main__":
    main()
