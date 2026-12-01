# Alpine Race Telemetry

Entry for the **Cloudflare × U.S. Ski & Snowboard Challenge**, Alpine Race Telemetry track. Submissions are due **2026-11-30**.

The goal is to turn the Beaver Creek World Cup race footage (men's Downhill, 4 Dec 2025; men's Super-G, 5 Dec 2025) into a coaching tool deployed on Cloudflare. It overlays live speed, elapsed time and time gained or lost against a reference run.

> **中文报告：** 用浏览器打开 [`report_zh.html`](report_zh.html)。里面有挑战说明、目前的发现、方案 A/B/C、路线图，以及给你填写意见的表单。

## What is in this repository

| Path | What it is |
|---|---|
| `report_zh.html` | Chinese report: the challenge, findings, options A/B/C, roadmap, decision form |
| `analysis/README.md` | Full English write-up: findings, solution design, validation, plan |
| `analysis/prototypes/` | Python prototypes: frame sampling, shot detection, broadcast OCR, run alignment, course model, validation |
| `analysis/figures/` | Figures used by the write-up |
| `analysis/data/` | Small derived data: OCR readings, run timings, alignments, course model |
| `requirements.txt` | Python packages the prototypes need |

## Not in git (see `.gitignore`)

- **Broadcast videos** (`*.mp4`, 17–19 GB each). Keep them in this folder; the scripts take their paths as arguments.
- **Files provided by the organizers**: the two `.docx` briefs and the Super-G course sheet `.xlsx`. They stay on disk until we confirm they may be redistributed in a shared repository. The derived course model is in `analysis/data/course_sg.json`.
- **Large intermediates** such as `*.npy` frame fingerprints and video clips. Regenerate them with the scripts.

## Super-G annotation player (`app/`)

A local web app for checking and annotating the Super-G footage.

- **Two independent players.** A shows any racer, B shows the winner by default. Each has its own timeline, frame stepping, mute button and start-time check. They can be linked (same course position, or same elapsed time).
- **Start check.** Every run has a predicted start (push-off) with its source and confidence. Correct it by stepping frames or dragging the timeline.
- **Landmark timeline.** 22 automatically found landmarks (camera views that recur in many runs) are shown as thumbnails with their coverage, e.g. "26/31", above one track per racer. Clicking a dot moves both players to that landmark.
- **Hand-picked moments.** "📌" on either player saves the current frame as a moment. The server then looks for the same place in every other run.

To run it:

1. Make the per-run clips (not in git, ~1 GB): `python3 -I analysis/prototypes/make_clips.py VIDEO app/data/clip_jobs.json app/clips`
2. Build the frame index into `analysis/cache/sg_index/` with `analysis/prototypes/index_video.py` (not in git, ~0.6 GB). It is needed to find hand-picked moments in other runs.
3. (Optional) Recompute the landmarks, ~2 min: `python3 -I analysis/prototypes/sg_landmarks.py discover analysis/cache/sg_index app/data/runs.js analysis/data/sg_landmarks --js app/data/landmarks.js --replay 8099.88`
4. Start the server: `python3 -I app/serve.py`, then open http://127.0.0.1:8765/

What is saved where:

| File | Content |
|---|---|
| `analysis/data/sg_start_annotations.json` | Start times checked or corrected in the app |
| `analysis/data/sg_moments.json` | Hand-picked moments and where they were found |
| `analysis/data/sg_landmarks.json` | Automatic landmarks: hits per racer, timing noise, start estimates |
| `analysis/data/sg_start_views.json` | Which camera shows each racer's push-off (classified by eye) |

## Cloudflare demo (`deploy/cloudflare/`)

A read-only build of the annotation player runs on Cloudflare. Workers Static Assets serve the page, a small Worker serves the read-only API, and R2 holds the clips and the precomputed thumbnails.

- Live demo: <https://alpine-telemetry-demo.alpine-telemetry-cloudflare-demo.workers.dev> (5 racers: bibs 6, 10, 9, 28, 19).
- Blind test on the Downhill video: <https://alpine-telemetry-demo.alpine-telemetry-cloudflare-demo.workers.dev/dh/> (10 runs, fully automatic).
- It plays, steps frame by frame and links the two players. Saving annotations and adding moments are switched off there, because they need the local Python server and ffmpeg.
- Each clip is streamed first, so a picture appears at once, and is downloaded whole into memory in the background. A strip under each player shows the progress; once it is complete, jumps and frame steps no longer wait for the network. The download gives way while a player that still streams needs the line.
- **Known limitation: video loading is slow.** Clips are 2.8–5.6 Mbps (1280×720, 59.94 frames/s) and are served through the Worker from R2, with no edge caching and no adaptive bitrate. While a clip is still streaming, a jump waits about 0.2–0.5 s on a fast line and 0.7–2 s at 10 Mbps. The two Downhill clips shown by default are 176 MB together: about 15–20 s to download on a fast line, almost 3 minutes at 10 Mbps. Playback and jumps are smooth only after the strip says the clip is downloaded. Measured on one Mac and one network; Safari and phones are untested. Measurements, causes and next steps: [`streaming_report_zh.md`](streaming_report_zh.md) (Chinese).
- Build, test and deploy steps are in [`deploy/cloudflare/README.md`](deploy/cloudflare/README.md). The deployment record is in `deploy/cloudflare/validation.md`.

## Automatic pipeline and blind test (`analysis/pipeline/`)

`analysis/pipeline/auto_pipeline.py` takes a broadcast video and nothing else. It finds the runs, drops replays, finds landmarks and estimates starts, with no OCR and no person or vision-language model looking at frames.

- Thresholds were set on the Super-G video. Check there: 28 of 31 runs found, no false run, start spread 0.13 s, timing noise 0.30 s per landmark.
- It was then run on the Downhill video without looking at the on-screen clock: 67 runs listed, 25 landmarks, self-estimated noise 0.29 s. The first attempt failed at one step; both attempts are documented in [`analysis/pipeline/BLIND_TEST.md`](analysis/pipeline/BLIND_TEST.md).
- Ten of those Downhill runs are on the demo site under `/dh/`. Nothing there has been scored against the official times yet.
- Report for the project owner (Chinese): `blind_test_zh.html`.

## Running the prototypes

- Python 3.13 with numpy and OpenCV: `pip install -r requirements.txt`.
- `ffmpeg` and `tesseract` on the PATH, e.g. `brew install ffmpeg tesseract`. Tested with ffmpeg 7.1.1 and tesseract 5.5.0.
- Run scripts with `python3 -I` and absolute paths. Example commands are in `analysis/README.md` §7.
