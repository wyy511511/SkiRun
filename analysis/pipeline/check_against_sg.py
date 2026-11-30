#!/usr/bin/env python3
"""
Training-video check: compare the automatic pipeline's output on the Super-G video with what is known
about that video from the earlier, partly manual work (app/data/runs.js, analysis/data/sg_*.json).

  python3 -I analysis/pipeline/check_against_sg.py WORK_DIR [OUT_JSON]

This is only meaningful for the Super-G video. It must not be run on the blind-test video: there is no
answer file for it in this repository, and the blind test is not allowed to look at answers.
"""
import json, os, sys
import numpy as np

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")


def main():
    work = sys.argv[1]
    R = json.load(open(os.path.join(work, "runs.json"))); A = json.load(open(os.path.join(work, "landmarks.json")))
    s = open(os.path.join(ROOT, "app/data/runs.js"), encoding="utf-8").read(); SG = json.loads(s[s.index("{"):].rstrip().rstrip(";"))
    M = json.load(open(os.path.join(ROOT, "analysis/data/sg_landmarks.json")))
    ann = json.load(open(os.path.join(ROOT, "analysis/data/sg_start_annotations.json")))["starts"]
    true, rel = {}, {}
    for r in SG["runs"]:                       # best-known start per bib
        b = str(r["bib"]); a = ann.get(b, {}); rel[r["bib"]] = r["rel"]
        true[r["bib"]] = a["start"] if a.get("status") == "corrected" else (M["starts"][b]["t"] if r["rel"] == "weak" and b in M["starts"] else r["push"])
    bibs = sorted(true); tp = np.array([true[b] for b in bibs])
    lead = R["reference"]["ref_start"] - max(t for t in tp if t <= R["reference"]["ref_start"] + 30)
    cand = {r["k"]: r for r in R["runs"]}; k2b = {}
    for k, r in cand.items():
        j = int(np.argmin(np.abs(tp - (r["cand"] - lead))))
        if abs(tp[j] - (r["cand"] - lead)) < 25:
            k2b.setdefault(bibs[j], []).append(k)
    used = A["runs_used"]
    got = {b: [k for k in ks if k in used] for b, ks in k2b.items()}
    missing = [b for b in bibs if not got.get(b)]
    false_runs = [k for k in used if not any(k in ks for ks in k2b.values())]
    err = {b: A["starts"][str(ks[0])]["t"] - true[b] for b, ks in got.items() if ks and str(ks[0]) in A["starts"]}
    e = np.array(list(err.values())); good = np.array([v for b, v in err.items() if rel[b] in ("manual", "auto")])
    mad = lambda x: float(1.4826 * np.median(np.abs(x - np.median(x))))
    out = {"reference_starts_s_from_true_push_off": round(float(lead), 2), "reference_length_s": round(R["reference"]["ref_end"] - R["reference"]["ref_start"], 1),
           "true_runs": 31, "recovered": 31 - len(missing), "missing_bibs": missing, "false_runs": len(false_runs),
           "replays_dropped": len(R["replays"]), "candidates": len(R["runs"]) + len(R["replays"]),
           "start_error_all": {"n": len(e), "median_s": round(float(np.median(e)), 2), "spread_s": round(mad(e), 2), "min_s": round(float(e.min()), 2), "max_s": round(float(e.max()), 2)},
           "start_error_well_known": {"n": len(good), "median_s": round(float(np.median(good)), 2), "spread_s": round(mad(good), 2)},
           "landmarks": len(A["landmarks"]), "coverage": [min(lm["n_ok"] for lm in A["landmarks"]), max(lm["n_ok"] for lm in A["landmarks"])],
           "noise_all_s": A["noise_all"], "manual_pipeline": {"landmarks": len(M["landmarks"]), "noise_all_s": M["noise_all"]}, "origin": A["origin"]}
    print(json.dumps(out, indent=1))
    if len(sys.argv) > 2:
        json.dump(out, open(sys.argv[2], "w"), indent=1)


if __name__ == "__main__":
    main()
