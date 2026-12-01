# Alpine Race Compare

Entry for the **Cloudflare × U.S. Ski & Snowboard Challenge**, Alpine Race Telemetry track.

A coaching tool that turns one broadcast video of a ski race into a side-by-side comparison of any two runs: time since the start, time gained or lost at the same place on the course, and pace. It runs on Cloudflare (Workers, Static Assets, R2).

⚠️ Strongly recommended: open demo in Google Chrome for the smoothest video playback.

| | |
|---|---|
| Super-G, 31 athletes | <https://alpine-telemetry-demo.alpine-telemetry-cloudflare-demo.workers.dev/> |
| Downhill, 64 athletes | <https://alpine-telemetry-demo.alpine-telemetry-cloudflare-demo.workers.dev/downhill/> |
| Method and benchmark (detailed report) | <https://alpine-telemetry-demo.alpine-telemetry-cloudflare-demo.workers.dev/report.html> ([`report_en.html`](report_en.html)) |
| Frozen blind-test output | <https://alpine-telemetry-demo.alpine-telemetry-cloudflare-demo.workers.dev/dh/> |
| A third race, results only | <https://alpine-telemetry-demo.alpine-telemetry-cloudflare-demo.workers.dev/zauchensee.html> |

## What a coach sees

- **Two videos side by side.** The right one starts with the fastest run; the left one is the athlete you pick. Both can be changed from a menu on each video or from the athlete list.
- **A box in the corner of each video**: time since the start, the gap to the other athlete at this place on the course, the pace against the other athlete, and the last official speed-trap value where the race has one.
- **A chart of where time is won or lost.** Under the videos: the gap of the left athlete to the right athlete along the whole course, green where the left athlete gains time and red where time is lost, with a band for the typical error. The official intermediate times are on the same chart as dots, with a bar that says how much was won or lost in each official section. A click in the chart moves both videos to that place.
- **Linked playback.** "Same place" keeps both videos at the same spot on the course; "same time" shows both at the same time after their start.
- **A landmark timeline.** Pictures of the places the program recognised, with the number of runs each was found in. A green solid frame means 80 % of runs or more, an orange dashed frame 40–80 %, a grey frame fewer.
- **Click a landmark, then an athlete.** A click on a landmark picture lists every athlete at that place; a click on an athlete, there or in the athlete list, opens that athlete at the place and brings the other video to the same place.
- **Landmarks by hand.** "Add landmark" turns the frame on screen into a new landmark with a name; it appears on every athlete's track (estimated for the others). "Set … here" fixes any landmark for one athlete. Where both athletes are set by hand, the gap shown at that place is the marked one.
- **Start correction.** Step to the frame where the athlete leaves the gate and press "Set start here". Everything for that athlete is recomputed at once.
- **A guide** that opens on the first visit and walks through these steps; its own pointer clicks a landmark and then an athlete to show what happens. The "? Guide" button brings it back. A grey "?" next to a start label or an athlete menu explains that one thing.

## Approach in short

The input is the broadcast file and nothing else: no course map, no start list, no timing data. A director cuts between the same cameras in the same order for every athlete, so every run shows the same sequence of views.

1. **Index.** Decode once; keep a 48×27 grey thumbnail and a change score per frame.
2. **Find the runs.** The 30 seconds that repeat most often belong to a run; sliding them over the video finds the others.
3. **Landmarks.** A view that appears in many runs is the same place seen by the same camera. Record when each run passes it.
4. **Start.** Estimated from a run's first landmarks. If the broadcast shows a race clock, a text-recognition script reads it instead.
5. **Compare.** Interpolate between landmarks. For any frame of athlete A, find the frame where athlete B is at the same place; the difference in time since the start is the gap.

The same code handles both disciplines. Every step is a plain script with fixed thresholds, so the same video gives the same result. No vision-language model is used.

## How good it is

The method was developed on the Super-G video, frozen, and then run on the Downhill video without reading its clock and without anyone looking at its frames. The result was scored afterwards against the official result document and the broadcast clock ([`analysis/pipeline/BLIND_TEST.md`](analysis/pipeline/BLIND_TEST.md)).

| Question | Result on the unseen video |
|---|---|
| Runs found | 64 of 64. Three extra entries: two runs listed twice, one replay not recognised |
| Same place on the course | matched frames are off by 0.28 s on average at the official timing points (worst 1.17 s, 276 comparisons) |
| Gap between two athletes | 0.28 s average error with an exact start; 0.57 s with the automatic start estimate; 1.39 s with no matching |
| Start time, automatic | 17.5 s late on this broadcast, and 0.5 s different from run to run. This is the weak point |

The Super-G video has no clock, but the official document has intermediate times, so the gaps its page shows were checked against them too: 0.28 s average error against the winner (95 comparisons, median 0.20 s) and 0.41 s over all pairs of finishers; the same check on the Downhill page gives 0.33 s against the winner (`analysis/pipeline/score/score_sg_splits.py`). Super-G is the development video, so this is a check of the page, not of how the method carries over.

On the last day the pipeline met a third video from another venue; see "Generalisation test" below.

The Downhill page therefore takes its start times from the broadcast clock and labels them as measured. Names, results, average speeds and speed-trap values on both pages come from the official result documents and are labelled as official. Gaps and pace are estimates and are labelled so.

## Generalisation test: women's downhill, Zauchensee (AUT), 10 Jan 2026 (not used in development)

Pipeline as of commit `dbc0875`: the same thresholds as the Downhill blind test (`770b6da`), plus one change made before the run without which a 30 fps file cannot be read at all (first item under "What broke").
No frame of this broadcast was viewed, before or after, and its clock was not read before the run was started. The official result was looked up while the video was downloading; it is not an input of the pipeline.

| Question | Result |
|---|---|
| Runs found | 55 of the 55 runs that the broadcast shows with a clock. 57 athletes started; the two who did not finish are not listed. 11 extra: ten runs listed twice, and a replay of the winner's run |
| Same place on the course | 0.14 s average error at the official timing points (123 comparisons against the winner; worst 2.26 s) |
| Gap, automatic start | 0.41 s average error |
| Start time, automatic | 8.3 s late; 0.37 s from run to run once that offset is removed |

Results page, with the federation's own video embedded and none of it hosted here: <https://alpine-telemetry-demo.alpine-telemetry-cloudflare-demo.workers.dev/zauchensee.html>. Full record: [`analysis/pipeline/THIRD_VIDEO.md`](analysis/pipeline/THIRD_VIDEO.md).

### What broke, in the order it broke

- **Frame rate.** The indexer counted 29.97 frames per second whatever the file said. Both challenge videos are 29.97, so it had never shown. This file has 30.00: every time would have drifted, by 8.7 s at the end of the broadcast. Changed before the run: a source with another rate is resampled.
- **Runs listed twice.** Ten runs got a second, weaker entry 3 to 17 s after the real one: the same footage matched at a second offset, with 1 to 5 landmarks where the real entry has 9 to 15.
- **A replay taken for a run.** The broadcast shows the winner's run again at the end. The replay rule compares pictures and missed it, and the pipeline then picked the replay as its reference run.
- **Start time.** The estimate marks where the shared camera sequence begins, which on this broadcast is 8.3 s after the push-off (17.5 s on Downhill, 0 s on Super-G where the rule was learned).
- **In the scoring tools, not in the pipeline:** the clock reader also assumed 29.97 fps, and it read one keyframe per second where a web copy has one every 4 to 7 s; the result-document parser listed the non-finishers twice.

### What was NOT changed

No threshold and no data were adjusted for this race before scoring. The one code change before the run is the frame-rate resampling above. Adjusted afterwards:

- A last stage, `prune`, was added to the pipeline: two entries closer together than athletes ever start are one run, and a replay passes every landmark after the same delay as the run it repeats. With it the same run gives exactly the 55 real runs and picks the winner as its reference; applied to the frozen Downhill output it gives exactly the 64. The alignment and start numbers above are unchanged by it.
- The scoring tools were fixed as listed above.
- Nothing was done about the start time or about athletes who do not finish.

## What it does not do yet

- **Speed in km/h from the video.** The page shows official average and speed-trap values, and an estimated pace in percent against the other athlete. The landmark method knows when two athletes are at the same place but not the distance between landmarks.
- **Starts on a clean feed** (no clock) are estimates: one or two frames with a close-up of the gate, up to about 0.6 s when the start was only shown as a replay. Correcting them is manual.
- **Video loading is slow** until a clip has been downloaded: a jump waits 0.2–0.5 s on a fast line and 0.7–2 s at 10 Mbps while streaming, about 0.01 s afterwards. The page shows the download progress.
- **Corrections stay in the browser** on the hosted pages (starts and hand-set landmarks); there is no shared store yet. The gain from hand-set landmarks is not benchmarked.
- Scored on three races from two venues (the third has a results page without hosted video), with one graphics package. The pages are checked in desktop Chrome; Safari and phones are untested.

The detailed report has the numbers behind each of these, what calibration buys, and what frame-by-frame AI reading would add and cost.

## Videos and data used

- The two broadcast files provided by the organizers: men's Downhill, Beaver Creek, 4 Dec 2025 (with on-screen graphics) and men's Super-G, 5 Dec 2025 (clean feed). They are not in the repository.
- The official result documents of both races from fis-ski.com, for names, results, intermediate times and speeds. Parsed tables are in `analysis/data/official/`.
- For testing only: the federation's public stream of the women's downhill at Zauchensee, 10 Jan 2026, and its official result document. The video is not in the repository, no clip was cut from it and no picture of it is hosted: its results page holds numbers and plays the federation's own video in the federation's player.
- The Super-G course sheet from the organizers is **not** used by the tool. An early physics prototype in `analysis/prototypes/course_model.py` reads it; nothing on the pages depends on it.

## Repository map

| Path | What it is |
|---|---|
| `app/index.html` | The player page: one file, no build step |
| `app/data/`, `app/downhill/data/`, `app/dh/data/` | Data of the Super-G page, the Downhill page, and the frozen blind-test output |
| `analysis/pipeline/auto_pipeline.py` | The automatic pipeline: video in, runs + landmarks + start estimates out |
| `analysis/pipeline/score/` | Scoring against the answers: official results parser, clock reader, scorer |
| `analysis/pipeline/export_coach.py` | Builds the Downhill page data from the frozen landmarks, the clock starts and the official results |
| `analysis/pipeline/BLIND_TEST.md` | Blind-test protocol, both attempts, and the scoring |
| `analysis/pipeline/THIRD_VIDEO.md` | A third video from another venue: result, and the pitfalls a new video brought |
| `analysis/pipeline/export_case.py`, `case_zauchensee.html` | The results page of that third race (numbers only; the video plays from the rights holder's player) |
| `analysis/data/score/dh_score.json` | Every benchmark number, per run and per timing point |
| `deploy/cloudflare/` | Worker, build and upload scripts, tests, deployment record |
| `report_en.html` | The detailed report, also served at `/report.html` |
| `analysis/README.md`, `analysis/prototypes/` | Earlier findings and prototypes (shot detection, broadcast text recognition, dense alignment, course model) |

`archive_reports_for_me/` holds the working reports written for the project owner, in Chinese, kept for the record: the blind-test report (`blind_test_zh.html`), the video-loading report (`streaming_report_zh.md`) and two earlier progress reports (`report_zh.html`, `sg_progress_zh.html`). Nothing on the site or in the scripts depends on them. `deploy/cloudflare/validation.md` and `deploy/cloudflare/architecture-notes.md` also have Chinese sections.

## Run it

Requirements: Python 3.13 with numpy and OpenCV (`pip install -r requirements.txt`), `ffmpeg` and `tesseract` on the PATH, Node 22 for the deployment tests. Run scripts with `python3 -I`.

```sh
# 1. the automatic pipeline on a broadcast file (about 15 min for 2 h 41 min of video on 8 cores)
python3 -I analysis/pipeline/auto_pipeline.py index "VIDEO.mp4" WORK
python3 -I analysis/pipeline/auto_pipeline.py runs WORK
python3 -I analysis/pipeline/auto_pipeline.py landmarks WORK
python3 -I analysis/pipeline/auto_pipeline.py prune WORK         # or "all VIDEO.mp4 WORK" for the four stages in one go

# 2. the local player with start correction and hand-picked moments (Super-G data)
python3 -I analysis/prototypes/make_clips.py "SG_VIDEO.mp4" app/data/clip_jobs.json app/clips
python3 -I app/serve.py            # http://127.0.0.1:8765/

# 3. the hosted site
cd deploy/cloudflare && npm ci
python3 -I prepare.py --thumbnails          # builds .generated/ (pages, data, media list)
python3 -I upload.py --remote --jobs 6      # clips and thumbnails to R2
npx wrangler deploy
```

The scoring commands are in section 7 of the report.

## Run it on a new race video

**What kind of video works.** A broadcast of a race in which athletes ski one at a time and the director shows every run with roughly the same sequence of cameras, so that some views come back in most runs. Those recurring views are what the method uses; it needs no course map, no start list and no clock. It has been run on three races: two venues, men and women, a clean feed, a feed with graphics, and a 30 fps web copy. Any frame rate and size is read. Slalom and giant slalom (two runs, other camera work) have not been tried.

**With a coding agent.** This project was built with one (Claude Code). Open the repository in the agent, put the video in a folder next to it, and say for example:

> Run `MY_RACE.mp4` through the pipeline as described in "Run it on a new race video" in the README. Tell me how many runs and landmarks it found and what `prune` removed. Do not upload or deploy anything.

**By hand.**

```sh
# 1. video in, runs + landmarks out (about 20 min for a 2.5 h broadcast on 8 cores; the index needs about 150 MB per hour)
python3 -I analysis/pipeline/auto_pipeline.py all MY_RACE.mp4 WORK
#    WORK/manifest.json: n_runs_used should be close to the number of starters; WORK/landmarks.json "pruned" says what was removed

# 2. optional, when the broadcast shows a clock and the official result PDF exists: score it
pdftotext -layout RESULTS.pdf RESULTS.txt
python3 -I analysis/pipeline/score/fis_official.py RESULTS.txt OFFICIAL.json
python3 -I analysis/pipeline/score/clock_scan.py MY_RACE.mp4 CLOCK.csv --parts 5 --every 0.5
python3 -I analysis/pipeline/export_web.py WORK MY_RACE.mp4 SCRATCH --prefix my --no-clips
python3 -I analysis/pipeline/score/score_dh.py SCRATCH/data OFFICIAL.json CLOCK.csv SCORE.json

# 3. a page: data and 720p clips for ten runs, starts as the pipeline estimates them
python3 -I analysis/pipeline/export_web.py WORK MY_RACE.mp4 app/my --prefix my --title "My race" --publish 10
```

To put that page on **your own Cloudflare account** (nothing in the repository holds an account id or a secret):

1. In `deploy/cloudflare/wrangler.jsonc` change `name` and the R2 `bucket_name` to your own, and add `/my/api/*` and `/my/clips/*` to `run_worker_first`.
2. In `deploy/cloudflare/src/worker.mjs` add `'my'` to `DATASETS`. In `deploy/cloudflare/prepare.py` copy the block that builds `/dh/` and point it at `app/my`.
3. `cd deploy/cloudflare && npm ci && npx wrangler login` (a browser window asks you to approve; the token stays in your home directory), enable R2 once in the dashboard, then `npx wrangler r2 bucket create YOUR-BUCKET`.
4. `python3 -I prepare.py --thumbnails && npm test && python3 -I upload.py --remote --jobs 6 && npx wrangler deploy`.

**What to watch for** (each of these happened; details in [`analysis/pipeline/THIRD_VIDEO.md`](analysis/pipeline/THIRD_VIDEO.md)):

- **The start time is an estimate and can be seconds off**, by a different amount on every broadcast. Gaps between athletes depend on it. Use the broadcast clock if there is one (step 2 reads it), or set starts by hand on the page.
- **Athletes who do not finish are not found.** The pipeline looks for the full camera sequence of a run.
- **The clock reader looks at one fixed place in the picture** (`CLOCK_BOX` in `analysis/prototypes/ocr_dh_graphics.py`, for 1920x1080 and this season's World Cup graphics). Other graphics need other numbers.
- **Names and results are not read from the video.** The automatic page numbers the runs in broadcast order. `analysis/pipeline/export_coach.py` adds official names, results and clock starts, but it is written for the Downhill data set: its paths have to be edited for another race.
- **Clip cutting has only been run on the two interlaced challenge files.** The landmark stage gets slow with many runs (it compares every pair).
- **Only publish video you have the right to publish.** The third video in this project is analysed locally and shown through the rights holder's own player.

## Who looked at what

- **Downhill:** while the data on the pages were produced and scored, no person and no AI model looked at frames. The clock was read by a text-recognition script after the blind result was frozen. Since the page went live on 30 Nov 2026 the project owner has used it like any visitor, and sent the AI assistant three screenshots of the interface that show small Downhill pictures. They were used for interface work only; no Downhill data was changed because of them, and the landmarks there still have no names.
- **Super-G:** during development an AI assistant looked at frames to name the 22 landmarks, to sort the 31 starts by camera type, and to set four starts frame by frame. These are labelled on the page.
- **Code:** written with an AI coding assistant (Claude Code) under the project owner's direction.

## Not in git

Broadcast videos, the organizers' documents, per-run clips, thumbnails and frame indexes (see `.gitignore`). The scripts regenerate everything from the videos.
