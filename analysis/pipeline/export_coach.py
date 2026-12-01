"""
Coach-facing data set for the Downhill page.

It combines three things and says which is which:
  * landmarks and their hits            from the automatic pipeline's frozen output (app/dh/data), unchanged
  * which listed run is which racer,    from the scoring step (analysis/data/score/dh_score.json): the on-screen
    and each racer's start time           race clock read by a script. Start times here are MEASURED, not estimated.
  * names, times, speeds                from the official result document (analysis/data/official/...)
Runs that the scoring showed to be double listings or a replay are left out.

Usage
  python3 -I export_coach.py OUT_APP_DIR        (writes OUT_APP_DIR/data/{runs,landmarks,start_views}.js)
The clips are cut separately: OUT_APP_DIR/data/clip_jobs.json -> analysis/prototypes/make_clips.py
"""
import json, os, subprocess, sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
FPS = 60000 / 1001
LEAD_S, CLIP_S = 8.0, 118.0
# Downhill: the three speed traps of the official document sit at these timing points (the speed that the broadcast
# shows when a racer passes Int1, Int3 and Int4 equals Sp1, Sp2 and Sp3 of the document).
TRAP_AT = {"Sp1": "Int1", "Sp2": "Int3", "Sp3": "Int4"}
PARTICLES = {"von", "van", "de", "di", "del", "della", "le", "la"}


def read_js(path):
    s = open(path, encoding="utf-8").read()
    return json.loads(s[s.index("{"):].strip().rstrip(";"))


def nice_name(official):
    """'VON ALLMEN Franjo' -> ('Franjo von Allmen', 'von Allmen'); the document writes family names in capitals."""
    toks = official.split()
    fam = [t for t in toks if t.upper() == t or t.lower() in PARTICLES]
    given = [t for t in toks if t not in fam]
    cap = lambda t: t.lower() if t.lower() in PARTICLES else "-".join(x.capitalize() for x in t.split("-"))
    family = " ".join(cap(t) for t in fam)
    return (" ".join(given) + " " + family).strip(), family


def enrich(run, q, length_m, trap_at=None):
    """Add the official facts of racer q to a run record."""
    full, family = nice_name(q["name"])
    run.update(name=full, short=family, nsa=q.get("nsa", ""))
    if q.get("time"):
        run.update(official=q["time"], rank=q.get("rank"))
        if length_m:
            run["avg_kmh"] = round(length_m / q["time"] * 3.6, 2)
    elif q.get("status"):
        run["status"] = "DNF" if "FINISH" in q["status"] else "DNS" if "START" in q["status"] else "DSQ"
    if q.get("splits"):
        run["splits"] = q["splits"]
    if trap_at and q.get("speeds_kmh") and q.get("splits"):
        traps = [[q["splits"][trap_at[k]], v] for k, v in sorted(q["speeds_kmh"].items()) if trap_at.get(k) in q["splits"]]
        if traps:
            run["traps"] = traps
    return run


def clip_len(path, default):
    if not os.path.isfile(path):
        return default
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path], capture_output=True, text=True)
    try:
        return round(float(r.stdout.strip()), 3)
    except ValueError:
        return default


def main():
    out = sys.argv[1]
    frozen_runs, frozen_lm = read_js(os.path.join(ROOT, "app/dh/data/runs.js")), read_js(os.path.join(ROOT, "app/dh/data/landmarks.js"))
    score = json.load(open(os.path.join(ROOT, "analysis/data/score/dh_score.json")))
    official = json.load(open(os.path.join(ROOT, "analysis/data/official/dh_2025-12-04_official.json")))
    by_bib = {q["bib"]: q for q in official["racers"]}
    start = {t["bib"]: t["start"] for t in score["truth"]}
    d2b = {L["display"]: L["bib"] for L in score["listed"] if L.get("primary") and L.get("bib")}      # listed run -> racer; extras are dropped

    runs = []
    for bib in sorted(start):
        cut = round(start[bib] - LEAD_S, 3)
        name = f"dh_bib{bib:02d}"
        r = {"bib": bib, "push": start[bib], "rel": "clock", "src": "broadcast clock (scoring step)",
             "clip": f"clips/{name}.mp4", "clip_cut": cut, "clip_start": round(cut - 1 / FPS, 4),
             "clip_dur": clip_len(os.path.join(out, "clips", name + ".mp4"), CLIP_S)}
        runs.append(enrich(r, by_bib[bib], official.get("course_length_m"), TRAP_AT))

    win = {r["bib"]: (r["clip_start"], r["clip_start"] + r["clip_dur"]) for r in runs}      # video time covered by each run's clip
    lms = []
    for l in frozen_lm["landmarks"]:
        hits = {str(d2b[int(d)]): h for d, h in l["hits"].items() if int(d) in d2b}
        # a hit after the end of that run's clip (finish-area shots, 110 s and more after the start) cannot be shown: leave it out
        hits = {b: h for b, h in hits.items() if win[int(b)][0] + 0.1 <= h["t"] <= win[int(b)][1] - 0.2}
        good = {b: h for b, h in hits.items() if h["cls"] in ("ok", "src")}
        if not good:
            continue
        src = d2b.get(l["src_bib"])
        if src is None or str(src) not in good:                     # the picture came from a run that was dropped: take another one
            src = int(min(good, key=int)); t_src = good[str(src)]["t"]
        else:
            t_src = l["t_src"]
        lms.append({"id": l["id"], "name": "", "src_bib": src, "t_src": t_src, "noise": l.get("noise"),
                    "t_med": round(float(np.median([h["t"] - start[int(b)] for b, h in good.items()])), 2),      # seconds after the REAL start
                    "n_ok": len(good), "n_maybe": len(hits) - len(good), "hits": hits})
    lms.sort(key=lambda l: l["t_med"])
    for r in runs:
        r["landmarks_found"] = sum(1 for l in lms if str(r["bib"]) in l["hits"] and l["hits"][str(r["bib"])]["cls"] in ("ok", "src"))

    winner = min((r for r in runs if r.get("official")), key=lambda r: r["official"])
    second = sorted((r for r in runs if r.get("official")), key=lambda r: r["official"])[1]
    SG = {"generated": frozen_runs.get("generated"), "video": frozen_runs["video"], "fps": FPS,
          "title": "Downhill · Beaver Creek, 4 Dec 2025",
          "subtitle": f"{len(runs)} athletes · start from the broadcast clock · landmarks found automatically",
          "xmax": 113, "no_start_views": True, "first": second["bib"],
          "ref": {"bib": winner["bib"], "push": winner["push"], "time": winner["official"], "label": "Fastest"},
          "course_length_m": official.get("course_length_m"), "sections": [], "gates": [],
          "provenance": {"landmarks": "automatic pipeline, frozen blind-test output (app/dh/data)",
                         "starts": "on-screen race clock, read by analysis/pipeline/score/clock_scan.py (about ±0.05 s)",
                         "names_times_speeds": official["source"],
                         "dropped_listed_runs": [L["display"] for L in score["listed"] if not L.get("primary")]},
          "clip_note": "clip currentTime t shows video time clip_start + t",
          "runs": runs}
    LM = {"generated": frozen_lm.get("generated"), "noise_all": 0.3, "landmarks": lms, "starts": {}}
    os.makedirs(os.path.join(out, "data"), exist_ok=True)
    for name, var, data in [("runs", "SG", SG), ("landmarks", "SG_LM", LM), ("start_views", "SG_SV", {"views": {}, "types": {}})]:
        with open(os.path.join(out, "data", name + ".js"), "w", encoding="utf-8") as fh:
            fh.write("window." + var + " = " + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n")
    json.dump([{"name": f"dh_bib{b:02d}", "start": round(start[b] - LEAD_S, 3), "dur": CLIP_S} for b in sorted(start)],
              open(os.path.join(out, "data", "clip_jobs.json"), "w"), indent=1)
    cov = sorted(l["n_ok"] for l in lms)
    print(f"{len(runs)} runs, {len(lms)} landmarks (found in {cov[0]}-{cov[-1]} runs); reference bib {winner['bib']} ({winner['name']}), left default bib {second['bib']}")
    print("landmark positions (s after the real start):", [(l["id"], l["t_med"], l["n_ok"]) for l in lms])


if __name__ == "__main__":
    main()
