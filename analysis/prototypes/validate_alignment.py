"""
Validate the course-map-free (camera-view DTW) alignment against OFFICIAL split times read from the
Downhill broadcast graphics.

For each official timing point k, run A's split time s_A,k is a known course position in A's run.
The alignment path maps it to the moment run B was at the same place: t_B = f(s_A,k).
  predicted delta  = f(s_A,k) - s_A,k          (map-free, from video only)
  official delta   = s_B,k - s_A,k             (from the on-screen timing)
  error            = predicted - official
Also reports the path similarity at that point (locked / medium / weak).

Usage
  python3 -I validate_alignment.py ALIGNMENT_CSV RUN_A_JSON RUN_B_JSON [OUT_JSON]
    ALIGNMENT_CSV : from align_runs_dtw.py (both runs started at their official starts)
    RUN_*_JSON    : from ocr_dh_graphics.py --analyse (official_times list)
"""
import csv, json, sys
import numpy as np


def main():
    path = list(csv.DictReader(open(sys.argv[1])))
    use_smooth = "--smoothed" in sys.argv and "delta_smoothed_s" in path[0]
    sys.argv = [a for a in sys.argv if a != "--smoothed"]
    ta = np.array([float(r["t_run_A_s"]) for r in path])
    tb = ta + np.array([float(r["delta_smoothed_s"]) for r in path]) if use_smooth else \
        np.array([float(r["t_run_B_s"]) for r in path])
    print("curve:", "physically smoothed gap" if use_smooth else "raw DTW path")
    sim = np.array([float(r["similarity"]) for r in path])
    A = json.load(open(sys.argv[2]))["official_times"]; B = json.load(open(sys.argv[3]))["official_times"]
    if len(A) != len(B):
        print(f"warning: {len(A)} vs {len(B)} official times; pairing in order")
    rows, errs, base_errs = [], [], []
    fa, fb = A[-1]["value_s"], B[-1]["value_s"]          # finish times -> naive baseline
    print(" point      run A     run B   official Δ   predicted Δ   error    similarity   | linear baseline Δ  error")
    for k, (a, b) in enumerate(zip(A, B)):
        sa, sb = a["value_s"], b["value_s"]
        if sa > ta.max():
            pred = None; s = None                     # beyond the aligned window
        else:
            i = np.searchsorted(ta, sa); i = min(max(i, 1), len(ta) - 1)
            # path is monotone; interpolate t_B at t_A = sa (average duplicates)
            pred = float(np.interp(sa, ta, tb)) - sa
            s = float(sim[max(i - 3, 0):i + 3].mean())
        off = sb - sa
        name = "finish" if k == len(A) - 1 else f"split {k + 1}"
        if pred is None:
            print(f" {name:8s} {sa:8.2f} {sb:8.2f}   {off:+8.2f}      (outside aligned window)")
            continue
        err = pred - off; errs.append(err)
        # naive baseline: final gap spread in proportion to elapsed time (what you'd get with no alignment)
        base = (fb - fa) * sa / fa; berr = base - off; base_errs.append(berr)
        conf = "locked" if s >= 0.6 else "weak" if s < 0.4 else "medium"
        print(f" {name:8s} {sa:8.2f} {sb:8.2f}   {off:+8.2f}     {pred:+8.2f}    {err:+6.2f}    {s:.2f} {conf:6s} |  {base:+8.2f}       {berr:+6.2f}")
        rows.append(dict(point=name, run_a_s=sa, run_b_s=sb, official_delta_s=round(off, 3),
                         predicted_delta_s=round(pred, 3), error_s=round(err, 3), similarity=round(s, 3),
                         baseline_delta_s=round(base, 3), baseline_error_s=round(berr, 3)))
    if errs:
        e, b = np.abs(errs), np.abs(base_errs)
        print(f"\ncamera-view alignment: mean |error| {e.mean():.3f} s, max {e.max():.3f} s | "
              f"linear baseline: mean {b.mean():.3f} s, max {b.max():.3f} s | n={len(e)}")
    if len(sys.argv) > 4:
        json.dump(dict(points=rows, mean_abs_error_s=float(np.mean(np.abs(errs))) if errs else None,
                       baseline_mean_abs_error_s=float(np.mean(np.abs(base_errs))) if base_errs else None),
                  open(sys.argv[4], "w"), indent=1)


if __name__ == "__main__":
    main()
