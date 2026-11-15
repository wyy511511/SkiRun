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

## Running the prototypes

- Python 3.13 with numpy and OpenCV: `pip install -r requirements.txt`.
- `ffmpeg` and `tesseract` on the PATH, e.g. `brew install ffmpeg tesseract`. Tested with ffmpeg 7.1.1 and tesseract 5.5.0.
- Run scripts with `python3 -I` and absolute paths. Example commands are in `analysis/README.md` §7.
