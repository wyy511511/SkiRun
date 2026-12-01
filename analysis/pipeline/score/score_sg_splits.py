"""
Check the gaps that a race page shows against the official intermediate times.

For a page's data set (runs.js, landmarks.js, published start corrections) and every pair of athletes that both have
official intermediate times: at each official timing point of athlete A, what gap to athlete B does the page show there,
and what is the official gap. The page's own start times are used as they are, so their errors are part of the result.
Two estimates are scored, both computed exactly as app/index.html does:
  map      the "same place" link: B's time at the place where A is (piecewise linear between the landmarks of each run)
  readout  the smoothed gap curve behind "vs" in the corner of the video and behind the gap chart

Nothing here is an input of the pipeline, and no frame is looked at.

Usage
  python3 -I score_sg_splits.py PAGE_DATA_DIR ANNOTATIONS.json OUT.json [--ref BIB]
  e.g.  python3 -I analysis/pipeline/score/score_sg_splits.py deploy/cloudflare/.generated/public/data \
            deploy/cloudflare/.generated/public/data/initial-annotations.json analysis/data/score/sg_split_score.json
"""
import json, math, os, sys
import numpy as np


def read_js(path):
    text = open(path, encoding="utf-8").read()
    return json.loads(text[text.index("{"):].strip().rstrip(";"))


def good(h):
    return h is not None and h.get("cls") in ("ok", "src")


def lerp(x, pts, i, j):
    """Piecewise linear from column i to column j, slope 1 outside (as in the page)."""
    if x <= pts[0][i]:
        return pts[0][j] + (x - pts[0][i])
    if x >= pts[-1][i]:
        return pts[-1][j] + (x - pts[-1][i])
    lo, hi = 0, len(pts) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if pts[mid][i] <= x:
            lo = mid
        else:
            hi = mid
    f = (x - pts[lo][i]) / (pts[hi][i] - pts[lo][i])
    return pts[lo][j] + f * (pts[hi][j] - pts[lo][j])


def main():
    data_dir, ann_path, out = sys.argv[1], sys.argv[2], sys.argv[3]
    sg, lm = read_js(os.path.join(data_dir, "runs.js")), read_js(os.path.join(data_dir, "landmarks.js"))
    ann = json.load(open(ann_path, encoding="utf-8")).get("starts", {})
    runs = {r["bib"]: r for r in sg["runs"]}
    ref_bib = int(sys.argv[sys.argv.index("--ref") + 1]) if "--ref" in sys.argv else sg["ref"]["bib"]
    marks = sorted(lm["landmarks"], key=lambda l: l["t_med"])

    def start_of(r):                                   # the page's startInfo(), without the visitor's own corrections
        a = ann.get(str(r["bib"]))
        if a and a.get("status") == "corrected" and a.get("start") is not None:
            return float(a["start"])
        s = lm.get("starts", {}).get(str(r["bib"]))
        return float(s["t"]) if r.get("rel") == "weak" and s else float(r["push"])

    def course_map(r):                                 # [[position, video time]]: the start and the reliable landmarks
        pts = [[0.0, start_of(r)]]
        for l in marks:
            h = l["hits"].get(str(r["bib"]))
            if good(h) and l["t_med"] > pts[-1][0] + 0.05 and h["t"] > pts[-1][1] + 0.05:
                pts.append([l["t_med"], h["t"]])
        return pts

    def gap_curve(a, b):                               # smoothed gap a - b at the landmarks both have (kernel 4 s), 0 at the start
        raw = [[0.0, 0.0, 2.0]]
        for l in marks:
            ha, hb = l["hits"].get(str(a["bib"])), l["hits"].get(str(b["bib"]))
            if good(ha) and good(hb) and l["t_med"] > raw[-1][0] + 0.02:
                raw.append([l["t_med"], (ha["t"] - start_of(a)) - (hb["t"] - start_of(b)), 1.0])
        sm = []
        for p in raw:
            w = [q[2] * math.exp(-((q[0] - p[0]) / 4) ** 2) for q in raw]
            sm.append([p[0], sum(wi * q[1] for wi, q in zip(w, raw)) / sum(w)])
        return sm

    maps = {b: course_map(r) for b, r in runs.items()}
    have = [r for r in sg["runs"] if r.get("splits")]
    names = [n for n in (have[0]["splits"].keys() if have else [])]
    rows = []
    for a in have:
        for b in have:
            if a is b:
                continue
            gc = gap_curve(a, b)
            for n in names:
                if n not in a["splits"] or n not in b["splits"]:
                    continue
                t_a = start_of(a) + a["splits"][n]                       # video time at which A passes the timing point
                pos = lerp(t_a, maps[a["bib"]], 1, 0)                    # the place, on the landmark scale
                b_there = lerp(pos, maps[b["bib"]], 0, 1) - start_of(b)  # B's time since the start at that place, by the map
                official = a["splits"][n] - b["splits"][n]
                rows.append({"a": a["bib"], "b": b["bib"], "point": n, "official_gap": round(official, 2),
                             "map_gap": round(a["splits"][n] - b_there, 3), "readout_gap": round(lerp(pos, gc, 0, 1), 3) if pos <= gc[-1][0] + 2 else None,
                             "landmarks_shared": len(gc) - 1})

    def stats(vals):
        v = np.abs(np.array([x for x in vals if x is not None], float))
        return None if not len(v) else {"n": int(len(v)), "mean_abs": round(float(v.mean()), 3), "median_abs": round(float(np.median(v)), 3),
                                        "p90_abs": round(float(np.quantile(v, 0.9)), 3), "max_abs": round(float(v.max()), 3)}

    def block(sel):
        out = {"map": stats([r["map_gap"] - r["official_gap"] for r in sel]),
               "readout": stats([None if r["readout_gap"] is None else r["readout_gap"] - r["official_gap"] for r in sel]),
               "no_alignment": stats([r["official_gap"] for r in sel])}      # what the error would be if the page always said "level"
        for n in names:
            pt = [r for r in sel if r["point"] == n]
            out[n] = {"map": stats([r["map_gap"] - r["official_gap"] for r in pt]), "readout": stats([None if r["readout_gap"] is None else r["readout_gap"] - r["official_gap"] for r in pt])}
        return out

    pairs = [r for r in rows if r["a"] < r["b"]]       # each pair once
    result = {"data": os.path.relpath(data_dir), "athletes_with_official_times": len(have), "timing_points": names, "reference": ref_bib,
              "against_reference": block([r for r in rows if r["b"] == ref_bib]), "all_pairs": block(pairs),
              "note": "error = shown gap minus official gap, in seconds; the page's own start times are used, so their errors are included",
              "rows_against_reference": [r for r in rows if r["b"] == ref_bib]}
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    json.dump(result, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    for key in ("against_reference", "all_pairs"):
        blk = result[key]
        print(key, "| map", blk["map"], "| readout", blk["readout"], "| if no alignment", blk["no_alignment"])
        for n in names:
            print("   ", n, "map", blk[n]["map"], "| readout", blk[n]["readout"])


if __name__ == "__main__":
    main()
