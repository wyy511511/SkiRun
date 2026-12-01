# Alpine Race Compare

Entry for the **Cloudflare × U.S. Ski & Snowboard Challenge**, Alpine Race Telemetry track.

A coaching tool that turns one broadcast video of a ski race into a side-by-side comparison of any two runs: time since the start, time gained or lost at the same place on the course, and pace. It runs on Cloudflare (Workers, Static Assets, R2).

| | |
|---|---|
| Super-G, 31 athletes | <https://alpine-telemetry-demo.alpine-telemetry-cloudflare-demo.workers.dev/> |
| Downhill, 64 athletes | <https://alpine-telemetry-demo.alpine-telemetry-cloudflare-demo.workers.dev/downhill/> |
| Method and benchmark (detailed report) | <https://alpine-telemetry-demo.alpine-telemetry-cloudflare-demo.workers.dev/report.html> ([`report_en.html`](report_en.html)) |
| Frozen blind-test output | <https://alpine-telemetry-demo.alpine-telemetry-cloudflare-demo.workers.dev/dh/> |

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

On the last day the pipeline met a third video: the federation's public stream of the women's downhill at Zauchensee (another venue, a 30 fps web copy). With the frozen thresholds it found all 55 runs that the broadcast shows with a clock, and matched places to 0.14 s on average; it also listed ten runs twice and took a replay for a run, and its start estimate was 8.3 s late. Two checks added that night (the `prune` stage) leave exactly the 55 real runs, and on the Downhill output exactly the 64. The pitfalls a new video brought (frame rate, sparse keyframes, and more) are in [`analysis/pipeline/THIRD_VIDEO.md`](analysis/pipeline/THIRD_VIDEO.md).

The Downhill page therefore takes its start times from the broadcast clock and labels them as measured. Names, results, average speeds and speed-trap values on both pages come from the official result documents and are labelled as official. Gaps and pace are estimates and are labelled so.

## What it does not do yet

- **Speed in km/h from the video.** The page shows official average and speed-trap values, and an estimated pace in percent against the other athlete. The landmark method knows when two athletes are at the same place but not the distance between landmarks.
- **Starts on a clean feed** (no clock) are estimates: one or two frames with a close-up of the gate, up to about 0.6 s when the start was only shown as a replay. Correcting them is manual.
- **Video loading is slow** until a clip has been downloaded: a jump waits 0.2–0.5 s on a fast line and 0.7–2 s at 10 Mbps while streaming, about 0.01 s afterwards. The page shows the download progress.
- **Corrections stay in the browser** on the hosted pages (starts and hand-set landmarks); there is no shared store yet. The gain from hand-set landmarks is not benchmarked.
- Scored on three races from two venues (the third as numbers only, no page), with one graphics package. The pages are checked in desktop Chrome; Safari and phones are untested.

The detailed report has the numbers behind each of these, what calibration buys, and what frame-by-frame AI reading would add and cost.

## Videos and data used

- The two broadcast files provided by the organizers: men's Downhill, Beaver Creek, 4 Dec 2025 (with on-screen graphics) and men's Super-G, 5 Dec 2025 (clean feed). They are not in the repository.
- The official result documents of both races from fis-ski.com, for names, results, intermediate times and speeds. Parsed tables are in `analysis/data/official/`.
- For testing only: the federation's public stream of the women's downhill at Zauchensee, 10 Jan 2026, and its official result document. The video is not in the repository, no clip was cut from it and nothing from it is published.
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

## Who looked at what

- **Downhill:** while the data on the pages were produced and scored, no person and no AI model looked at frames. The clock was read by a text-recognition script after the blind result was frozen. Since the page went live on 30 Nov 2026 the project owner has used it like any visitor, and sent the AI assistant three screenshots of the interface that show small Downhill pictures. They were used for interface work only; no Downhill data was changed because of them, and the landmarks there still have no names.
- **Super-G:** during development an AI assistant looked at frames to name the 22 landmarks, to sort the 31 starts by camera type, and to set four starts frame by frame. These are labelled on the page.
- **Code:** written with an AI coding assistant (Claude Code) under the project owner's direction.

## Not in git

Broadcast videos, the organizers' documents, per-run clips, thumbnails and frame indexes (see `.gitignore`). The scripts regenerate everything from the videos.
