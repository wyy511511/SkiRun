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

## Running the prototypes

- Python 3.13 with numpy and OpenCV: `pip install -r requirements.txt`.
- `ffmpeg` and `tesseract` on the PATH, e.g. `brew install ffmpeg tesseract`. Tested with ffmpeg 7.1.1 and tesseract 5.5.0.
- Run scripts with `python3 -I` and absolute paths. Example commands are in `analysis/README.md` §7.
