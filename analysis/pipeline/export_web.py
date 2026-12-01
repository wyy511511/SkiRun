#!/usr/bin/env python3
"""
Turn the automatic pipeline's output into a data set for the web player (app/index.html).

  python3 -I analysis/pipeline/export_web.py WORK_DIR VIDEO APP_DIR --prefix dh --title "..." [--publish 10] [--no-clips]
  (--no-clips writes the data only: for scoring a video whose pictures are not to be published)

Writes APP_DIR/data/{runs.js, landmarks.js, start_views.js, publish.json} and cuts 720p clips for the
published runs into APP_DIR/clips/ (make_clips.py). Nothing here looks at frames or reads graphics.
Every choice is a fixed rule:
  - runs are numbered in broadcast order (the pipeline does not know bib numbers or names)
  - reference run = the fastest run between the first and the last landmark that at least half of the runs
    have (a duration between two landmarks does not depend on the start estimate)
  - published runs = that reference plus runs spread evenly over the broadcast
"""
import json, os, subprocess, sys, time
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
PROTO = os.path.join(HERE, "..", "prototypes")
FIELD = 1001 / 60000          # make_clips.py: clip time t shows video time clip_cut - one field + t
LEAD_S, TAIL_S = 21.0, 15.0   # clip starts this long before the start estimate, ends this long after the last landmark
ABS_PM_S = 1.0                # the absolute start on a new video is not better than about +/-1 s (camera lag learned on Super-G)


def opt(name, default=None):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default


def good(h):
    return h is not None and h["cls"] in ("ok", "src")


def fastest(lms, used, share=0.5):
    wide = [lm for lm in lms if lm["n_ok"] >= share * len(used)]
    if len(wide) < 2:
        return None
    a, b = wide[0], wide[-1]
    d = {k: b["hits"][str(k)]["t"] - a["hits"][str(k)]["t"] for k in used if good(a["hits"].get(str(k))) and good(b["hits"].get(str(k)))}
    if len(d) < 5:
        return None
    return min(d, key=d.get), a["id"], b["id"], d


def main():
    work, video, app = sys.argv[1], sys.argv[2], sys.argv[3]
    prefix, n_pub = opt("--prefix", "dh"), int(opt("--publish", "10"))
    R = json.load(open(os.path.join(work, "runs.json"))); A = json.load(open(os.path.join(work, "landmarks.json")))
    lms, used, starts = A["landmarks"], A["runs_used"], A["starts"]
    info = {r["k"]: r for r in R["runs"]}
    # Display numbers: 1..N in broadcast order over the runs that were kept (the pipeline's own numbers have
    # gaps where weak candidates were rejected).
    order = sorted(used, key=lambda k: info[k]["cand"]); num = {k: i + 1 for i, k in enumerate(order)}
    for lm in lms:
        lm["hits"] = {str(num[int(b)]): h for b, h in lm["hits"].items() if int(b) in num}
        lm["src_bib"] = num[lm["src_bib"]]
    starts = {str(num[int(k)]): v for k, v in starts.items() if int(k) in num}
    info = {num[k]: dict(info[k], pipeline_k=k) for k in order}
    A["pipeline_ids"] = {str(num[k]): k for k in order}
    A["picked"] = [dict(x, src_bib=num.get(x["src_bib"], x["src_bib"])) for x in A.get("picked", [])]
    used = A["runs_used"] = [num[k] for k in order]
    A.pop("weak_accepted", None); A.pop("weak_rejected", None)
    hits_of = {k: sum(1 for lm in lms if good(lm["hits"].get(str(k)))) for k in used}
    f = fastest(lms, used)
    ref = f[0] if f else max(used, key=lambda k: hits_of[k])
    idx = sorted(set(int(round(x)) for x in np.linspace(0, len(used) - 1, n_pub)))
    pub = [used[i] for i in idx if str(used[i]) in starts]
    if ref not in pub:
        j = int(np.argmin([abs(used.index(k) - used.index(ref)) for k in pub])); pub[j] = ref
    pub = sorted(pub)
    t_last = max(lm["t_med"] for lm in lms)
    for k in starts:                                    # honest absolute uncertainty on a video without any calibration
        starts[k]["pm"] = round(max(starts[k]["pm"], ABS_PM_S), 1)
    os.makedirs(os.path.join(app, "data"), exist_ok=True); os.makedirs(os.path.join(app, "clips"), exist_ok=True)
    jobs, runs = [], []
    for k in used:
        st = starts.get(str(k), {}).get("t", info[k]["cand"]); cut = round(st - LEAD_S, 3)
        name = f"{prefix}_run{k:02d}"
        if k in pub:
            jobs.append({"name": name, "start": cut, "dur": round(LEAD_S + t_last + TAIL_S, 3)})
        runs.append({"bib": k, "push": round(st, 3), "rel": "weak", "src": "automatic pipeline", "cand": info[k]["cand"],
                     "score_full": info[k]["score_full"], "score_first20": info[k]["score_first20"],
                     "note": "" if info[k]["cls"] == "run" else "弱候选", "landmarks_found": hits_of[k], "pipeline_k": info[k]["pipeline_k"],
                     "clip": f"clips/{name}.mp4", "clip_cut": cut, "clip_start": round(cut - FIELD, 4), "clip_dur": round(LEAD_S + t_last + TAIL_S, 3)})
    jp = os.path.join(app, "data", "clip_jobs.json"); json.dump(jobs, open(jp, "w"), indent=1)
    t0 = time.time()
    if "--no-clips" not in sys.argv:
        subprocess.run([sys.executable, "-I", os.path.join(PROTO, "make_clips.py"), video, jp, os.path.join(app, "clips"), "--workers", "4"], check=True)
    for r in runs:
        p = os.path.join(app, r["clip"])
        if os.path.exists(p):
            r["clip_dur"] = round(float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p]).decode().strip()), 3)
    sg = {"generated": time.strftime("%Y-%m-%d"), "video": os.path.basename(video), "fps": 60000 / 1001,
          "title": opt("--title", "盲测"), "subtitle": opt("--subtitle", ""), "blind": True,
          "unit": {"pre": "第 ", "post": " 段"}, "xmax": round(t_last + 8), "no_start_views": True, "first": pub[0] if pub[0] != ref else pub[1],
          "start_note": "出发时刻由程序自动推算，没有人工校对",
          "ref": {"bib": ref, "push": next(r["push"] for r in runs if r["bib"] == ref), "time": None,
                  "label": "参考：程序估计最快" if f else "参考：标志点最多"},
          "sections": [], "gates": [], "runs": runs,
          "clip_note": "clip currentTime t shows video time clip_start + t"}
    A["starts"] = starts
    w = lambda name, var, obj: open(os.path.join(app, "data", name), "w", encoding="utf-8").write(
        "window." + var + " = " + json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + ";\n")
    w("runs.js", "SG", sg); w("landmarks.js", "SG_LM", A)
    w("start_views.js", "SG_SV", {"views": {str(k): "auto" for k in used}, "types": {}, "replay_shown": {}})
    json.dump({"publish": pub, "reference": ref, "reference_rule": {"fastest_between": [f[1], f[2]], "runs_compared": len(f[3]),
                                                                    "durations_s": {str(k): round(v, 2) for k, v in sorted(f[3].items(), key=lambda x: x[1])[:8]}} if f else None,
               "clips_s": round(time.time() - t0)}, open(os.path.join(app, "data", "publish.json"), "w"), indent=1)
    print(f"export: {len(used)} runs, reference {ref}, published {pub}, clips cut in {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
