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

**Attempt 2: completed.** Two crashes or output errors were fixed on the way, neither of which changes a threshold or the run list: run number 99 collided with a number reserved by `sg_landmarks.py` when there are more than 98 candidates, and a trailing comment had swallowed two output fields of `runs.json`.

Output of attempt 2 (`analysis/data/auto/dh_runs.json`, `dh_landmarks.json`, `dh_manifest.json`). These are the pipeline's own statistics; none of them has been compared with the on-screen clock or with results.

| Item | Value |
|---|---|
| Video | 2 h 41 min; processed in about 15 min on 8 cores (index 639 s, runs 9 s, landmarks 257 s) |
| Candidates | 116: 65 clear runs from pass 1, 51 weak |
| Runs listed | 67 = 65 + 2 weak candidates with at least 4 landmarks; 49 weak rejected; 0 replays |
| Doubtful by the pipeline's own numbers | 3: display numbers 28 and 60 (weak), 34 (starts 19 s after 33, probably the same run twice) |
| Possibly missed | 3 places where the start interval is twice the usual one |
| Start intervals | about 120 s (17 times), 140 s (9), 85 s (31), one pause of about 23 min |
| Landmarks | 25; 4-18 per run, median 13; each found in 7-65 of 67 runs |
| Timing noise per landmark hit | 0.29 s (self-estimate) |
| Runs without a landmark in the first 20 s | 11 |
| Start camera begins to move | 1.72 s before the first landmark (34 runs, spread 1.5 s; Super-G 0.6 s); push-off = that minus 1.1 s |
| Reference run for the web page | display number 4: fastest between the first and last widely shared landmark (70.31 s; runs 11 and 67 within 0.25 s, less than the noise) |

Known flaw seen in the output: a pass-2 candidate counts as confirmed when it lies within 20 s of a pass-1 run, so two candidates near the same pass-1 run are both confirmed. That is how run 34 got in. Not fixed, because fixing it now would be tuning on the test video.

Web page: ten runs (display numbers 4, 8, 16, 23, 30, 38, 45, 52, 60, 67: the reference plus runs spread evenly over the broadcast) are published at `/dh/` of the demo site. The broadcast clock is visible in that footage, so a viewer can check the overlay against it.

## Scoring against the answers (2026-11-30, afternoon)

The blind result was frozen and published first (commit `3c18fd2`, 02:23). In the afternoon the project owner asked for it to be scored and allowed public sources. Scoring reads the result; it does not change it, and nothing here was fed back into the pipeline.

Answers used:

- The official result document of the race (public PDF on fis-ski.com): 64 starters, 63 finishers, bib 58 did not finish; four intermediate times and the finish time for every finisher. Parsed by `score/fis_official.py` into `analysis/data/official/dh_2025-12-04_official.json`.
- The race clock shown in the broadcast. `score/clock_scan.py` crops the clock box at every keyframe (10,433 of them) and reads it with tesseract. No person and no vision-language model looked at a frame. Every keyframe with a running clock gives "frame time minus clock value"; all keyframes of one run agree on it, which gives the true start of each run to about 0.05 s.
- 64 runs have a running clock. 63 of them were identified by intermediate times that appear on screen and equal the official values; the remaining one is bib 58, by start order. No conflict with the start order.

Result (`score/score_dh.py` -> `analysis/data/score/dh_score.json`):

| What | Said at the time of the blind test | Answer |
|---|---|---|
| Runs | 67 listed; 28, 34 and 60 doubtful; three doubled intervals where a run may be missing | 64 real runs, **all 64 found**. Three extra entries: 28 and 34 are second listings of runs 27 and 33; 67 is a full replay of the winner's run that the replay rule did not catch. 60 is real (bib 58, did not finish). The doubled intervals are the three breaks in the start list. |
| Start time | uncertainty about 1 s | **17.5 s late** (15.6 to 19.5 s). None of the 64 is within 1 s. What the pipeline finds is the beginning of the camera sequence that all runs share, which on this broadcast is about 17.5 s after the push-off. |
| Start time, run to run | "should be reliable" (0.13 s on Super-G) | After removing the common offset: mean absolute deviation 0.52 s (0.29 s for the 31 runs that have the first landmark, 0.74 s for the 33 that do not); 55 of 64 within 1 s. |
| Same place on the course | timing noise 0.29 s per landmark (self-estimate) | At the official timing points, inside the landmark range: mean absolute error **0.28 s**, median 0.25 s, 90 % below 0.56 s, worst 1.17 s (276 comparisons, 62 runs against the reference). |
| Time gap as the page shows it | "not affected by the start offset" | Mean absolute error **0.57 s**, median 0.42 s, 90 % below 1.3 s, worst 2.2 s. The run-to-run start error goes straight into the gap. Doing nothing (assuming equal elapsed time at equal place) gives 1.39 s. |
| Fastest run | run 4, "not reliable": 4, 11 and 67 within the noise | Run 11 is the winner (bib 11, 1:29.84). Run 4 is second (bib 4, +0.30 s). Run 67 is the replay of run 11. |

How the gap was scored: for a run and an official timing point, the true video time of the crossing is "true start + official time". The landmark map of that run turns it into a course position, and the map of the reference run turns the position into a time for the reference. "Alignment only" compares that time with the reference's own official time, using true starts. "As the page shows it" uses the pipeline's own start estimates on both sides. With four other reference runs the alignment error is 0.23 to 0.36 s and the shown gap error 0.56 to 0.84 s.

What this changes:

- The start estimate is the weak part, both in absolute terms and from run to run. Reading the clock where the broadcast shows one would give the start to about 0.05 s and bring the shown gap error down to the alignment error. That makes the clock an input, so such values must be labelled as measured. Not done yet; it needs the owner's decision.
- The replay rule needs a second test: a candidate whose landmark times differ from an earlier run by a constant (spread 0.02 s here, against 0.3 to 0.5 s between different runs) is a replay.
- The demo page under `/dh/` still shows the frozen blind result, including run 67 and the late start times.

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

## After the blind test: a third video, and a `prune` stage (2026-11-30, night)

The pipeline was run on a third video from another venue; the record is in [`THIRD_VIDEO.md`](THIRD_VIDEO.md). Scoring it
showed the same two faults as on the Downhill video, only more often: runs listed twice (10 there, 2 here) and a replay
of the winner's run listed as a run. A last stage, `prune`, now removes both from the finished landmark table. It changes
no threshold of the earlier stages. Applied to a copy of the frozen Downhill output it turns the 67 entries into the
correct 64 (entries 28, 34 and 67 go); on the Super-G output it changes nothing. The frozen files in
`analysis/data/auto/dh_*` and the `/dh/` page stay as they were.

Two assumptions that the two challenge videos had hidden were also removed: the indexer and the clock reader no longer
take 29.97 frames per second for granted, and the clock reader can sample at a fixed rate instead of at keyframes.
