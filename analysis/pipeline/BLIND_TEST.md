# Blind test protocol: run the frozen pipeline on a second video

**Question.** The judges will run the tool on race videos it has not seen. Does the pipeline that was developed on the Super-G video work on another video, with no manual step and no tuning?

**Test video.** `MEN DHWRLD DTY F 04-DEC-2025 10h27m59s29.mp4` (Downhill, 2 h 41 min). The Super-G video is the training video.

## Rules

1. **Frozen before the run.** `auto_pipeline.py` and every threshold in its `PARAMS` were fixed on the Super-G video and committed before the `runs` and `landmarks` stages were run on the Downhill video. The commit that adds this file is that freeze. Only the decoding pass (`index`) ran earlier; it has no tunable parameter.
2. **One input.** The pipeline receives the video file and nothing else: no start list, no results, no course data, no timestamps.
3. **No answers.** The Downhill broadcast shows the official clock, split times and speed on screen. The pipeline does not read them (no OCR, no template matching on graphics). The fingerprints it uses are 27 x 48 pixel grey thumbnails of the whole frame; digits are not legible at that size.
4. **No vision-language model, no human reading of frames.** Every step is a deterministic script. During the blind run nobody looks at Downhill frames to make a decision, and the assistant does not open Downhill images or screenshots.
5. **No scoring during the run.** Comparing the output with the on-screen clock is a separate, later step. It needs the user's go-ahead and will be reported separately.
6. **Bugs may be fixed, thresholds may not.** If the run crashes, the crash is fixed and the fix is listed. If the result is poor, it is reported as it is.

## Disclosure

- On 2026-11-14, before this protocol existed, two Downhill runs were explored with OCR to validate the alignment idea (`analysis/data/dh_*`, figures 08-11, `analysis/README.md` sections 3 and 6). The pipeline does not read those files, and no number from them is used anywhere in `analysis/pipeline/`.
- Two constants come from the Super-G video and may not transfer: the run window is derived from the video itself, but the camera lag `origin_camera_lag_s = 1.1` (how long after the push-off the start camera begins to move) and the weak-candidate rule (`weak_min_hits = 4`) were set on Super-G.

## What the pipeline does

| Stage | What it does | Was manual on Super-G before |
|---|---|---|
| `index` | One decoding pass: grey thumbnail and shot-change score per frame | no |
| `runs` | Finds the half minute that repeats most often, slides it over the video, keeps the clear high scorers, measures how far the common camera sequence reaches, picks a reference run, slides the whole run over the video, drops replays | yes: the reference run was picked by eye |
| `landmarks` | Camera views that return in many runs give a table landmark x run -> video time; weak candidates count as runs only if enough landmarks are found in them | names and start views were added by eye (not used here) |
| start estimate | Relative: from each run's first landmarks. Absolute: the start camera goes from waiting to following; that moment, minus the camera lag, is taken as the push-off | yes: four push-offs were read frame by frame |

## Log of attempts on the Downhill video

**Attempt 1 (commit a6db887, the freeze): failed at the run-extent step.** Pass 1 worked (64 clear matches of the repeated half minute, 120 / 140 / 85 s apart, no look-alike above the gap). The rule that measures how long one run is then returned 481 s, the limit of its search. Output kept in `analysis/data/auto/dh_attempt1_runs.json`. Cause, found from similarity statistics only (no frame was looked at, no graphic was read):

- the old rule compared single seconds with a tolerance that grew with distance; the Downhill picture has a higher similarity between unrelated seconds (90th percentile 0.49, Super-G 0.41), so that test saturated;
- the start interval is regular, so the next racer's run lines up across runs as well as the racer's own run does.

**Rule 2 (this commit), then attempt 2.** The extent is now measured with the same time-locked 30 s match as pass 1, on a 5 s grid, and only between pairs of runs whose distance to the neighbouring run differs by more than 15 s (so a regular interval cannot line up the neighbour's run). The share of matching pairs is 0.00 outside the run on both videos. This is a change of method after seeing a failure on the test video, so the Downhill video is no longer an untouched test for this one step. It is still blind to the answers: the on-screen clock, splits and results were not read at any point.

## Training-video check (Super-G, answers known)

`python3 -I analysis/pipeline/check_against_sg.py analysis/cache/sg_auto` -> `analysis/data/auto/sg_training_check.json`

| Measure | Rule 1 (freeze) | Rule 2 (used for attempt 2) | Earlier, partly manual pipeline |
|---|---|---|---|
| Live runs found | 30 of 31 | 28 of 31 (bibs 14, 29, 31 missed) | 31 of 31 |
| False runs | 0 | 0 (72 candidates, 1 replay dropped) | 0 |
| Start, spread between runs | 0.07 s | 0.13 s | 0.06 s |
| Start, constant offset | -0.05 s | -0.01 s (by construction: the camera lag was learned here) | reference read by eye |
| Landmarks | 22 | 22, found in 5-25 of 28 runs | 22, found in 8-28 of 31 runs |
| Timing noise per landmark hit | 0.33 s | 0.30 s | 0.27 s |

The constant offset is the number most likely to be different on another video.

## Commands

```sh
python3 -I analysis/pipeline/auto_pipeline.py index "VIDEO.mp4" WORK   # about 11 min for 2 h 41 min on 8 cores
python3 -I analysis/pipeline/auto_pipeline.py runs WORK
python3 -I analysis/pipeline/auto_pipeline.py landmarks WORK
```

Outputs: `WORK/runs.json`, `WORK/landmarks.json`, `WORK/manifest.json`.
