"""
Score the frozen blind-test result on the Downhill video against the answers.

Answers used (none of them is an input of the automatic pipeline):
  * the official result document (start order, intermediate and final times)  -> fis_official.py
  * the race clock shown in the broadcast, read at every keyframe               -> clock_scan.py
What is scored: the published data set in app/dh/data (runs.js, landmarks.js), exactly as the demo shows it.

  1. run list     which listed runs are real, which real runs are missing
  2. start time   listed start minus the moment the on-screen clock starts
  3. time gaps    at each official timing point of a run, where does the landmark alignment say the reference
                  racer was, compared with where the official time says he was
  4. the reference pick

Usage
  python3 -I score_dh.py APP_DATA_DIR OFFICIAL.json CLOCK_SCAN.csv OUT.json [--ref DISPLAY_NUMBER]
"""
import csv, json, os, re, sys
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "prototypes"))
import ocr_dh_graphics as O

MATCH_MIN_SAMPLES = 12       # a real run shows a running clock on at least this many keyframes ...
MATCH_MIN_SPAN_S = 20.0      # ... spread over at least this long
CLOCK_STEP_S = 0.1           # the running clock shows tenths


def read_js(path):
    s = open(path, encoding="utf-8").read()
    return json.loads(s[s.index("{"):].strip().rstrip(";"))


def true_runs(scan_csv):
    """Runs as the broadcast clock shows them: every keyframe with a running clock gives (frame time - clock value);
    all keyframes of one run agree on that value to within the clock's 0.1 s step."""
    rows = [(float(r["pts_s"]), r["raw"]) for r in csv.DictReader(open(scan_csv))]
    run_s, held = [], []
    for t, raw in rows:
        v = O.parse_clock(raw)
        if v is None:
            continue
        m = re.search(r'\.(\d{1,2})(?!\d)', raw)
        nd = len(m.group(1)) if m else 0
        (run_s if nd == 1 else held).append((t, v))
    off = sorted((t - v, t, v) for t, v in run_s)
    groups, cur = [], []
    for o in off:
        if cur and o[0] - cur[-1][0] > 0.2:
            groups.append(cur); cur = []
        cur.append(o)
    if cur:
        groups.append(cur)
    runs = []
    for g in groups:
        ts = sorted(x[1] for x in g)
        if len(g) < MATCH_MIN_SAMPLES or ts[-1] - ts[0] < MATCH_MIN_SPAN_S:
            continue
        o = np.array([x[0] for x in g])
        # the clock shows the elapsed time cut to 0.1 s, so (t - shown) lies in [start, start + 0.1): take the middle
        start = float(np.median(o)) - CLOCK_STEP_S / 2
        runs.append({"start": round(start, 3), "offset_min": round(float(o.min()), 3), "offset_max": round(float(o.max()), 3),
                     "n_clock": len(g), "clock_from": round(ts[0], 2), "clock_to": round(ts[-1], 2),
                     "max_shown": round(max(x[2] for x in g), 1)})
    runs.sort(key=lambda r: r["start"])
    for r in runs:                                   # official-looking values (two decimals) seen during this run
        r["held"] = sorted({round(v, 2) for t, v in held if r["start"] + v - 0.5 <= t <= r["start"] + v + 6.0})
    return runs, len(rows), len(run_s)


def identify(runs, official):
    """Which racer is each clock run? By the intermediate times shown on screen; start order is only the fallback."""
    racers = official["racers"]
    for i, r in enumerate(runs):
        best = []
        for q in racers:
            sp = q.get("splits") or {}
            hit = [k for k, v in sp.items() if v in r["held"]]
            if hit:
                best.append((len(hit), q["bib"], hit))
        best.sort(reverse=True)
        r["by_splits"] = best[0][1] if best and (len(best) == 1 or best[0][0] > best[1][0]) else None
        r["splits_seen"] = best[0][2] if r["by_splits"] else []
    return runs


def course_map(lms, key, start):
    """[(position, video time)] as the player builds it: start, then the reliable landmark hits in course order."""
    pts = [(0.0, start)]
    for l in lms:
        h = l["hits"].get(str(key))
        if h and h["cls"] in ("ok", "src") and l["t_med"] > pts[-1][0] + 0.05 and h["t"] > pts[-1][1] + 0.05:
            pts.append((l["t_med"], h["t"]))
    return pts


def lerp(x, pts, i, j):
    if x <= pts[0][i]:
        return pts[0][j] + (x - pts[0][i])
    if x >= pts[-1][i]:
        return pts[-1][j] + (x - pts[-1][i])
    for a, b in zip(pts, pts[1:]):
        if a[i] <= x <= b[i]:
            return a[j] + (x - a[i]) / (b[i] - a[i]) * (b[j] - a[j])


def stats(v):
    v = np.abs(np.array(v, float))
    return None if not len(v) else {"n": int(len(v)), "mean_abs": round(float(v.mean()), 3), "median_abs": round(float(np.median(v)), 3),
                                    "p90_abs": round(float(np.percentile(v, 90)), 3), "max_abs": round(float(v.max()), 3)}


def main():
    app, official_json, scan_csv, out = sys.argv[1:5]
    SG, LM = read_js(os.path.join(app, "runs.js")), read_js(os.path.join(app, "landmarks.js"))
    official = json.load(open(official_json))
    by_bib = {q["bib"]: q for q in official["racers"]}
    lms = LM["landmarks"]
    listed = []
    for r in SG["runs"]:
        s = LM["starts"].get(str(r["bib"]))
        hits = sorted(l["hits"][str(r["bib"])]["t"] for l in lms if str(r["bib"]) in l["hits"] and l["hits"][str(r["bib"])]["cls"] in ("ok", "src"))
        listed.append({"display": r["bib"], "start_listed": s["t"] if s else r["push"], "pm_shown": s["pm"] if s else None,
                       "hits": hits, "n_landmarks": len(hits), "pipeline_k": r.get("pipeline_k")})

    # ---------- the answers ----------
    truth, n_key, n_running = true_runs(scan_csv)
    identify(truth, official)
    n_id = sum(1 for t in truth if t["by_splits"])
    order_ok = len(truth) == official["n_start_list"]
    for i, t in enumerate(truth):
        t["bib"] = t["by_splits"] if t["by_splits"] else (i + 1 if order_ok else None)
        t["bib_from"] = "intermediate times on screen" if t["by_splits"] else ("start order" if order_ok else "unknown")
    conflicts = [(i + 1, t["by_splits"]) for i, t in enumerate(truth) if order_ok and t["by_splits"] and t["by_splits"] != i + 1]

    # ---------- 1. run list ----------
    for L in listed:
        mid = float(np.median(L["hits"])) if L["hits"] else L["start_listed"] + 40
        inside = [t for t in truth if t["start"] - 5 <= mid <= t["start"] + 110]
        L["truth"] = min(inside, key=lambda t: abs(mid - t["start"] - 45)) if inside else None
    found = {}
    for L in listed:
        if L["truth"] is not None:
            found.setdefault(L["truth"]["start"], []).append(L)
    false = [L["display"] for L in listed if L["truth"] is None]
    dup = [[L["display"] for L in v] for v in found.values() if len(v) > 1]
    missed = [t for t in truth if t["start"] not in found]
    for v in found.values():                         # the listed run with most landmarks stands for the real run
        v.sort(key=lambda L: -L["n_landmarks"])
        for k, L in enumerate(v):
            L["primary"] = k == 0
    main_runs = [v[0] for v in found.values()]

    # ---------- 2. start time ----------
    for L in listed:
        if L["truth"] is not None:
            L["bib"] = L["truth"]["bib"]; L["start_true"] = L["truth"]["start"]; L["start_error"] = round(L["start_listed"] - L["truth"]["start"], 3)
    err = np.array([L["start_error"] for L in main_runs])
    med = float(np.median(err))
    start_summary = {"n": int(len(err)), "median_error_s": round(med, 2), "min_s": round(float(err.min()), 2), "max_s": round(float(err.max()), 2),
                     "spread_after_removing_the_common_offset": stats(err - med),
                     "within_1s_as_claimed": int((np.abs(err) <= 1.0).sum()), "within_1s_of_the_common_offset": int((np.abs(err - med) <= 1.0).sum()),
                     "within_0.5s_of_the_common_offset": int((np.abs(err - med) <= 0.5).sum())}

    # ---------- 3. time gaps at the official timing points ----------
    ref_display = int(sys.argv[sys.argv.index("--ref") + 1]) if "--ref" in sys.argv else SG["ref"]["bib"]   # --ref N: try another reference run
    ref = next((L for L in main_runs if L["display"] == ref_display), None)
    names = official["split_names"]
    rows, per_split = [], {k: {"aligned": [], "shown": [], "naive": [], "aligned_extrapolated": []} for k in names}
    if ref is not None and by_bib.get(ref["bib"], {}).get("splits"):
        rs = by_bib[ref["bib"]]["splits"]
        ref_map = course_map(lms, ref["display"], ref["start_listed"])
        ref_lo, ref_hi = (ref_map[1][0], ref_map[-1][0]) if len(ref_map) > 1 else (0, 0)
        for L in main_runs:
            q = by_bib.get(L["bib"]) or {}
            if L is ref or not q.get("splits") or len(L["hits"]) < 2:
                continue
            m = course_map(lms, L["display"], L["start_listed"])
            for k in names:
                if k not in q["splits"] or k not in rs:               # the official document leaves a timing point blank now and then
                    continue
                T = L["start_true"] + q["splits"][k]                 # video time at which this racer crossed timing point k
                pos = lerp(T, m, 1, 0)                               # where the landmark map says that is on the course
                Tref = lerp(pos, ref_map, 0, 1)                      # when the reference racer was at that place, by the map
                inside = L["hits"][0] <= T <= L["hits"][-1] and ref_lo <= pos <= ref_hi
                e_align = (Tref - ref["start_true"]) - rs[k]         # 0 if the map is right
                true_gap = q["splits"][k] - rs[k]
                shown_gap = (T - L["start_listed"]) - (Tref - ref["start_listed"])   # what the page shows, with its own start estimates
                rows.append({"display": L["display"], "bib": L["bib"], "split": k, "inside_landmarks": bool(inside), "official_gap": round(true_gap, 2),
                             "alignment_error": round(e_align, 3), "shown_gap": round(shown_gap, 3), "shown_gap_error": round(shown_gap - true_gap, 3)})
                if inside:
                    per_split[k]["aligned"].append(e_align); per_split[k]["shown"].append(shown_gap - true_gap); per_split[k]["naive"].append(true_gap)
                else:
                    per_split[k]["aligned_extrapolated"].append(e_align)
    allv = lambda key: [x for k in names for x in per_split[k][key]]
    gaps = {"reference": None if ref is None else {"display": ref["display"], "bib": ref["bib"]},
            "inside_landmarks": {"alignment_error": stats(allv("aligned")), "gap_shown_on_the_page_error": stats(allv("shown")),
                                 "no_alignment_baseline": stats(allv("naive"))},
            "beyond_landmarks": {"alignment_error": stats(allv("aligned_extrapolated"))},
            "by_timing_point": {k: {"inside": stats(per_split[k]["aligned"]), "shown": stats(per_split[k]["shown"]), "baseline": stats(per_split[k]["naive"]),
                                    "beyond": stats(per_split[k]["aligned_extrapolated"])} for k in names}}

    # ---------- 4. the reference pick ----------
    winner = min((q for q in official["racers"] if "time" in q), key=lambda q: q["time"])
    w_run = next((L for L in main_runs if L["bib"] == winner["bib"]), None)
    pick = {"picked_display": SG["ref"]["bib"], "picked_bib": None if ref is None else ref["bib"],
            "picked_official_rank": None if ref is None else by_bib[ref["bib"]].get("rank"),
            "picked_official_time": None if ref is None else by_bib[ref["bib"]].get("time"),
            "winner_bib": winner["bib"], "winner_time": winner["time"], "winner_display": None if w_run is None else w_run["display"]}

    doc = {"scored": "app/dh/data (blind-test result frozen in commit 3c18fd2)", "official": official["source"],
           "clock_scan": {"keyframes": n_key, "running_clock_readings": n_running, "runs_with_a_clock": len(truth),
                          "identified_by_intermediate_times": n_id, "start_order_conflicts": conflicts},
           "run_list": {"listed": len(listed), "real_runs_in_the_broadcast": len(truth), "official_starters": official["n_start_list"],
                        "real_runs_found": len(found), "listed_but_not_a_run": false, "listed_twice": dup,
                        "real_runs_missed": [{"bib": t["bib"], "start": t["start"]} for t in missed]},
           "start_time": start_summary, "time_gaps": gaps, "reference_pick": pick,
           "truth": [{k: t[k] for k in ("bib", "bib_from", "start", "n_clock", "clock_from", "clock_to", "max_shown", "splits_seen")} for t in truth],
           "listed": [{k: L.get(k) for k in ("display", "bib", "start_listed", "start_true", "start_error", "n_landmarks", "primary")} for L in listed],
           "gap_rows": rows}
    json.dump(doc, open(out, "w"), indent=1, ensure_ascii=False)

    p = print
    p(f"clock: {n_key} keyframes, {n_running} running-clock readings, {len(truth)} runs with a clock; {n_id} identified by intermediate times; conflicts with start order: {conflicts or 'none'}")
    p(f"1. run list: listed {len(listed)}, real runs {len(truth)} (official starters {official['n_start_list']}); found {len(found)}, not a run {false}, listed twice {dup}, missed bibs {[t['bib'] for t in missed]}")
    p(f"2. start: median error {start_summary['median_error_s']:+.2f} s (min {start_summary['min_s']:+.2f}, max {start_summary['max_s']:+.2f}); after removing it: {start_summary['spread_after_removing_the_common_offset']}")
    p(f"   within 1 s as claimed: {start_summary['within_1s_as_claimed']}/{len(err)}; within 1 s of the common offset: {start_summary['within_1s_of_the_common_offset']}/{len(err)}")
    p(f"3. gaps vs reference {gaps['reference']}:")
    p(f"   inside landmarks: alignment {gaps['inside_landmarks']['alignment_error']}")
    p(f"                     as shown  {gaps['inside_landmarks']['gap_shown_on_the_page_error']}")
    p(f"                     baseline  {gaps['inside_landmarks']['no_alignment_baseline']}")
    p(f"   beyond landmarks: alignment {gaps['beyond_landmarks']['alignment_error']}")
    for k in names:
        b = gaps["by_timing_point"][k]
        p(f"   {k}: inside {b['inside']} | shown {b['shown']} | beyond {b['beyond']}")
    p(f"4. reference pick: {pick}")
    p("wrote", out)


if __name__ == "__main__":
    main()
