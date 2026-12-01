# Alpine Race Telemetry: findings, solution design, prototypes

Cloudflare x U.S. Ski & Snowboard Challenge, Alpine Race Telemetry track. Submissions due **2026-11-30**.
Analysis done 2026-11-14 on both Beaver Creek men's videos (Downhill 4 Dec, Super-G 5 Dec 2025) and the Super-G course-set spreadsheet.

---

## TL;DR

1. **The two videos are opposite cases, and the solution should use that.**
   - **Super-G** is a *clean feed* with no clock on screen. Timing must come from video events: start push-off, gate passages, finish. The course spreadsheet is available.
   - **Downhill** is a *dirty feed* carrying the official running clock, 4 split times plus the finish, a **LIVE SPEED** gauge, speeds at the timing points, sector gaps and racer names. The OCR prototype reads them reliably. Example: the winner's run gives start ±1 ms, splits 25.77 / 50.71 / 1:04.72 / 1:20.11, finish **1:29.84**, the same as the official result graphic.
2. **Validate on the Downhill, apply to the Super-G.**
   - The course-map-free method aligns two runs by matching camera views.
   - I checked it against the official Downhill split gaps for Odermatt vs Cochran-Siegle (+0.30 s at the finish).
   - After physically constrained smoothing, it predicted the 4 intermediate gaps with a **mean error of 0.04 s (max 0.09 s)**. A naive baseline managed 0.23 s (max 0.39 s).
   - That is one pair and four checkpoints: promising, not yet proof.
3. **The Super-G course sheet adds the metric layer:**
   - a distance axis in metres and "Gate X/37";
   - absolute speed as distance ÷ time;
   - terrain sections;
   - a physics speed model;
   - a "what is 1 km/h worth at each gate" map;
   - gate anchors that tighten the alignment.
4. **Disk:** both videos are now present (36 GB in total), with ~12 GB free.

---

## 1. Folder inventory

| File | What it is |
|---|---|
| `START HERE - Challenge Guide.docx` (+ identical `(1)` copy) | Challenge overview, dates, submission rules, links |
| `Alpine Telemetry Starter Pack.docx` (+ identical `copy`) | The brief: required overlays, judging criteria, course-sheet column definitions |
| `MEN SGWRLD CLN F 05-DEC-2025 10h42m59s29.mp4` | Super-G, **clean feed**, 2h22m, 16.9 GB |
| `MEN DHWRLD DTY F 04-DEC-2025 10h27m59s29.mp4` | Downhill, **dirty feed (with graphics)**, 2h41m, 19.1 GB |
| `2025-12-05_Beaver-Creek_WC_Men_SG_1Run.xlsx` | Optional Super-G course-set sheet (37 gates + finish) |
| `analysis/` | This write-up, prototypes, figures, data |

Both videos: 1920×1080 H.264 ~15.5 Mbps, **29.97 fps flagged interlaced (1080i, top field first)**, stereo AAC, keyframe every ~0.97 s. Software decode runs at ≈7.7× realtime; hardware (VideoToolbox) decode fails on these streams.

---

## 2. Super-G footage (clean feed): what it contains (verified by sampling)

| Fact | Evidence | Why it matters |
|---|---|---|
| **No clock, split or speed graphics during runs** (only pre-race graphics and occasional "TEAM RADIO" captions) | `figures/01_*` | Timing must come from video events |
| Pre-race 0:00–0:09; racing in blocks with long pauses (≈0:33–0:59, ≈1:20–1:31, ≈1:45–2:12); podium ≈2:19; racers ≈1:45 apart; at least one crash (bib 1) | `figures/01_*` | Splitting the feed into runs must skip pauses and flag runs that didn't finish |
| **Each run follows the same pattern:** start-hut close-up (bib readable) → sometimes a start-wand close-up → wide start shot → 12–18 shots of 3–15 s from **fixed cameras, same order every run** → finish → reactions → replays | `figures/02_*` | The camera sequence is the backbone of the map-free alignment |
| **Replays are bracketed by animated logo transitions** ("FIS" logo wipe, "FIS BEAVER CREEK" wipe) | `figures/02_*`, `04_*` | Detect them and exclude replays from timing |
| **Start push-off is measurable when the wand camera is shown** (bib 3: boots behind the wand at 12:24.50, through it at 12:24.75) **but that camera isn't always shown** (racer at ≈10:37: wide shot only) | `figures/03_*` | Wand close-up ±2 fields; otherwise wide-shot exit ±0.1–0.2 s |
| **The finish line is often out of frame** (bib 3 is already standing up at 13:36.4) | `figures/04_*` | Video-only finish ≈ ±0.2–0.3 s; rough bib 3 run time ≈ 71.3 ± 0.4 s |
| **Audio is natural sound only**; start-clock countdown tones visible (~1.5 kHz once per second, then ~1 kHz) | `figures/05_*` | Locates a start (±1–2 s); not a timing trigger |
| Flat light and snowfall (low contrast) | `figures/01_*` | Camera-view matching locks 53% of a run (vs 65% on the sunny Downhill) |

---

## 3. Downhill footage (dirty feed): what it contains (verified)

**Structure.**
- 0:00–0:09: pre-race show (course preview names sections such as "BRINK" and "GOLDEN EAGLE"; "1ST RACER STARTS IN 1:00" at 0:08).
- ≈0:09–1:56: continuous racing (bibs 1 to ~55, about 2 min apart).
- ≈1:56–2:18: **"RACE INTERRUPTED"** (~22 min).
- 2:18–2:27: racing resumes (bib 59 onward).
- 2:28: result list, **Marco Odermatt wins in 1:29.84**.
- Then interviews, highlights, and the podium from 2:37. Sunny with hard tree shadows. `figures/08_*`

**Broadcast graphics** (positions in 1920×1080; `figures/09_*`):

| Graphic | Where | Content |
|---|---|---|
| Running race clock | bottom right (x≈1500–1920, y≈925–978) | 0.1 s while running; **official split/finish time to 0.01 s** at timing points (plus gap to leader, green/red) |
| **LIVE SPEED gauge** | bottom centre-left (x≈845–1005, y≈950–1010) | integer km/h, live (changes several times per second), **only in some camera shots** (~17 of ~90 s per run) |
| Speed at timing point | same gauge | one decimal + difference to leader, Longines-branded (e.g. "95.7 km/h, −3.3") |
| Split gap stack | right side (x≈1760–1920, y≈555–620) | cumulative gaps to leader at passed timing points |
| SECTORS panel | right side | per-sector rank + gap (5 sectors = 4 intermediates + finish) |
| Name bar | bottom | bib, name, nation, finish time, rank/gap; leader's time as "time to beat" |
| Sector mini-map | top right | course trace coloured by gain/loss, sector gap |
| Others | | standings / result lists, "RACE INTERRUPTED", "NEXT RACER STARTS IN", jump-distance bar ("33.0 m"), "TEAM RADIO" |

**OCR prototype results** (`prototypes/ocr_dh_graphics.py`). The method:
- a fixed darkness threshold (Otsu thresholding fails on snow and hexagon backgrounds), then tesseract 5, single-line mode, digits only;
- about 1× realtime at full frame rate with 8 threads;
- the **start time** comes from intersecting every 0.1 s clock tick. Ticks aren't frame-aligned, so their phase drifts and the intersection shrinks to ~2 ms. The result includes a constant graphics latency that cancels between runs.

| | Odermatt (bib 11), winner | Cochran-Siegle (bib 4) | Gap (Cochran-Siegle − Odermatt) |
|---|---|---|---|
| Start (video s) | 1837.934 ±0.001 | 898.264 ±0.0015 | |
| Split 1 | 25.77 (89.2 km/h) | 25.68 (90.5 km/h) | **−0.09** |
| Split 2 | 50.71 | 51.27 | +0.56 (**sector 2: +0.65**) |
| Split 3 | 1:04.72 (119.8 km/h) | 1:05.12 (118.8 km/h) | +0.40 (sector 3: −0.16) |
| Split 4 | 1:20.11 (95.7 km/h) | 1:20.54 (99.0 km/h) | +0.43 (sector 4: +0.03) |
| Finish | **1:29.84** | **1:30.14** | **+0.30** (sector 5: −0.13) |

**Self-consistency checks passed:**
- the +0.30 finish gap equals the broadcast standings graphic;
- Odermatt's on-screen "95.7, −3.3" at split 4 equals 95.7 − 99.0, Cochran-Siegle's speed there;
- every official time appears 0.02–0.05 s after the running clock reaches it.

**Coaching story from data alone:** *Cochran-Siegle was ahead at split 1, lost the race in sector 2 (−0.65 s), and won back 0.29 s over the remaining sectors.*

---

## 4. Solution design

### 4.1 Core idea: the broadcast cameras are the measuring instrument
Cameras are fixed and operators keep the skier in frame, so **what the camera is looking at encodes where the skier is on the course**. Match camera views between run A and run B with a monotonic dynamic-time-warping (DTW) path `t_B = f(t_A)`. That gives:
- the **time gap** at the same course point, `f(t_A) − t_A`;
- the **relative speed**, `v_B/v_A = 1/f′(t_A)`;
- a **confidence** for every point, from how well the views match.

**Crucial refinement, validated on the Downhill.** The raw match path is noisy: it swings faster than physics allows. So the gap curve is fitted by **penalized least squares**, weighted by match confidence and pinned at known anchors:
- start and finish always;
- the 4 official splits on the Downhill;
- gate passages on the Super-G.

The smoothing strength is set by physics (gap trends change over ~10 s), not tuned to results.

### 4.2 Two modes, one product
| | Downhill (dirty feed) | Super-G (clean feed) |
|---|---|---|
| Elapsed time | **OCR of the official clock** (start ±1 ms) | Frame count from the detected start (wand camera / wide-shot exit / manual) |
| Anchors | 4 official splits + finish | Finish (video), **gate passages** via the course sheet |
| Gap between anchors | Smoothed camera-view alignment | Smoothed camera-view alignment |
| Speed | **LIVE SPEED gauge** (measured, ~19% coverage) + speeds at timing points; filled in by the alignment slope | `Δs/Δt` between gates (course sheet) + physics prior + alignment slope |
| Labels | mostly MEASURED | mostly ESTIMATED / COURSE DATA |

On the Downhill the feed already has graphics, so **our overlay must not cover them**: put it top-left or in a side panel, or offer a toggle that blurs the broadcast graphics.

### 4.3 Honest uncertainty: every number carries a source tag
`MEASURED` (OCR / frame count), `INTERPOLATED` (alignment between anchors), `MODEL` (physics prior), `COURSE DATA` (sheet), `MANUAL` (annotated). Bands come from the validation errors (§6); weak-match stretches are drawn dashed.

### 4.4 Cloudflare architecture
- **Offline pipeline** (Python, ffmpeg and OpenCV, all on the Mac). It splits runs, drops replays, runs OCR, detects start and finish, aligns runs and estimates speed. Output: per-run deinterlaced MP4 clips plus telemetry JSON.
- **R2**: clips and JSON (≈60 + 30 runs at 720p60 ≈ 5–6 GB, inside the 10 GB free tier).
- **Workers (static assets + API)**: the web app.
- **D1**: runs, racers, anchors, manual corrections.
- *Optional:* Workers AI to word the coaching summary (constrained to computed numbers); Durable Objects for a shared coach session.
- **Front end**: `<video>` plus a canvas overlay synced with `requestVideoFrameCallback`. Below the video, gap and speed charts and section gain/loss bars (sector bars like `figures/11_*`), plus a correction mode.

### 4.5 Stretch: ghost overlay
Inside matched shots, estimate a background homography between frame A(τ) and frame B(τ), warp B's skier into A's frame, and blend.

---

## 5. What the course spreadsheet adds (Super-G only, optional)

### 5.1 What is in it
- **37 gates + finish**, 1,672.9 m of straight-line gate-to-gate distance, **528.8 m drop**, mean pitch 0.316. Gate spacing is 22–54 m (median 47 m).
- **Delayed gates:** 5, 19, 23.
- **Steepest segments:** G7 (0.53), G4, G11, G9, G13. **Flattest:** G30 (0.075), G29, G31.
- **Biggest turns:** G4 53°; G10, G16, G12, G6 about 46°; G22 44°.
- **Consistency:** Pitch and Bearing equal Drop/Distance and Offset/Distance exactly.
- **Caveats:**
  - the totals row's SUM formulas have no saved values (`course_model.py` recomputes them);
  - the **Angle column's definition is undocumented**, so it's used only as `|angle|`;
  - there are **no GPS coordinates**.

### 5.2 Methods it enables
| # | Method | What it adds | Status |
|---|---|---|---|
| 1 | **Course-distance axis** (0–1,673 m) | Compare by metres; overlay "Gate 17/37 · 812 m" | built (`data/course_sg.*`) |
| 2 | **Gate-to-gate speed** `v = Δs/Δt` | Best absolute speed for Super-G: ±1–3% timing error per ~47 m segment, plus a **1–3% low bias** (the skier's arc is longer than the straight line, ≈2.7% for a 46° turn) | method; needs gate-passage times |
| 3 | **Physics prior** (§5.3) | Interpolates speed between gates, covers hidden or far shots, predicts the nearest gate from elapsed time | built |
| 4 | **Energy ceiling** `v_next ≤ √(v² + 2gΔh)` | Rejects impossible speed estimates | built (`max_speed_bound`) |
| 5 | **Terrain sections** | "upper steep G3–G14", "flats G27–G31" | built |
| 6 | **Speed-carry sensitivity** | Speed deficit → seconds at the finish | built |
| 7 | **Turn severity and rhythm** (`|angle|`, delayed gates, turn radius 39–86 m at the big gates) | Flags where line choice matters | built (data) |
| 8 | **Gate anchors for the alignment** | Gates are known course positions, which pin the alignment as the splits do on the Downhill (§6 shows anchors + smoothing work) | method |
| 9 | **Semi-automatic gate labelling** | The model suggests "≈ G17", the annotator confirms with one key; a camera coverage map is learned once | method |

### 5.3 Prototype results (`prototypes/course_model.py` → `figures/07_sg_course_profile_and_speed_prior.png`)
**Sections:**

| Section | Gates | Metres | Pitch |
|---|---|---|---|
| Start | G1–G2 | 0–56 | 0.35 |
| **Upper steep** | G3–G14 | 56–620 | **0.41** |
| Middle | G15–G26 | 620–1182 | 0.30 |
| **Flats** | G27–G31 | 1182–1394 | **0.13** |
| Final | G32–Finish | 1394–1673 | 0.29 |

**Physics prior.** Air drag (0.30 m², air density 0.90, 100 kg), glide friction 0.04, and a **turn-drag term proportional to cornering force**, with turn curvature taken from each gate's angle. Calibrated to the rough 71.3 s run, the turn-drag coefficient is **0.30** (0.25–0.35 across drag variants).
- **Energy budget:** 54% of the potential energy is lost to turning, 27% to air, 12% to glide friction, and 7% remains as finish speed (a loss-free run would take 45.6 s).
- **Speeds:** ~73–104 km/h in the steep upper section, a peak of ~108 km/h, ~68 km/h minimum in the flats.
- **Uncertainty:** expected gate times within ±0.45 s from the parameters alone.
- **Status:** a *prior*, never shown as a measurement.

Two earlier model variants failed sanity checks and are documented:
- drag-only needed an implausible 0.90 m² drag area;
- a per-gate loss implied −23% speed per sharp gate.

**Speed-carry sensitivity** (finish-time cost of losing 1 km/h right after a gate):

`G3–G13 38–46 ms | G17–G22 55–70 | G23–G25 76–87 | G26–G29 90–94 ms (max) | G31 63 | G35 30 | G37 3`

Speed carried into the flats is worth about 2.3× more than speed in the steep upper section.

---

## 6. Validation: map-free alignment vs official Downhill splits

Odermatt vs Cochran-Siegle:
- the start and finish are pinned (known in both modes);
- the 4 intermediate gaps are **predicted from video only** and compared with the OCR'd official gaps;
- broadcast graphics are masked out of the image matching;
- 65% of the path is locked and 16% weak.

| Point | Official gap | Raw path | **Smoothed (product method)** | Naive baseline (final gap spread evenly) |
|---|---|---|---|---|
| Split 1 | −0.09 | −0.30 | **−0.16** | +0.09 |
| Split 2 | +0.56 | +0.80 | **+0.56** | +0.17 |
| Split 3 | +0.40 | +0.60 | **+0.40** | +0.22 |
| Split 4 | +0.43 | +0.60 | **+0.52** | +0.27 |
| **Mean / max error** | | 0.21 / 0.24 s | **0.04 / 0.09 s** | 0.23 / 0.39 s |

Figure: `figures/11_dh_gap_validation_and_live_speed.png`. Data: `data/dh_validation_*.json`, `data/dh_alignment_*.csv`.

**Reading this honestly:**
- It is **one pair of runs and 4 checkpoints**. The exact 0.00 matches are partly luck.
- The smoothing strength was fixed from physics before evaluation, and no split information was used (only the start and finish).
- The raw path alone is barely better than the baseline. The physically constrained smoothing is what makes it work.
- The Super-G is harder (flat light: 53% locked vs 65%), so expect larger errors there unless gate anchors are added.

**Next validation steps:**
- run 10+ Downhill pairs (all runs are OCR-able), leaving one split out at a time;
- report the error distribution in the app;
- try skier-in-frame correction (operators frame faster and slower skiers differently).

---

## 7. Prototypes

All use Python 3 + numpy + OpenCV + ffmpeg (+ tesseract for OCR), already installed. Run with `python3 -I` and absolute paths.

| Script | Purpose | Example |
|---|---|---|
| `sample_frames.py` | One thumbnail every N s | `sample_frames.py VIDEO /tmp/thumbs --every 60` |
| `contact_sheet.py` | Labelled contact sheets | `contact_sheet.py /tmp/thumbs /tmp/sheet 5 6` |
| `shot_detect.py` | Camera cuts + per-frame 96×54 grey fingerprints | `shot_detect.py VIDEO 1832 103 /tmp/wA` (~14 s per 100 s of video) |
| `audio_spectrogram.py` | Spectrograms around starts | `audio_spectrogram.py VIDEO spec.jpg 728:20` |
| `align_runs_dtw.py` | **Map-free alignment** + physically smoothed gap; options `--mask-graphics --anchor-end --step N`; `PREFIX_A,PREFIX_B` for separate windows | `align_runs_dtw.py /tmp/wA,/tmp/wB 1837.934 1927.774 898.264 988.404 dtw.png align.csv --mask-graphics --anchor-end` |
| `ocr_dh_graphics.py` | **Downhill OCR**: clock + LIVE SPEED per frame; `--analyse` → start (tick intersection), official splits/finish, speed at timing points, live-speed trace | `ocr_dh_graphics.py VIDEO 1832 1935 run.csv --fps 29.97` then `--analyse run.csv run.json` |
| `validate_alignment.py` | Predicted vs official split gaps (+ naive baseline); `--smoothed` | `validate_alignment.py align.csv A.json B.json out.json --smoothed` |
| `plot_dh_comparison.py` | Gap + live-speed comparison figure | `plot_dh_comparison.py align.csv A.json B.json out.png "Name A" "Name B"` |
| `read_xlsx.py` | Dump any .xlsx (standard library only) | `read_xlsx.py COURSE.xlsx` |
| `course_model.py` | Course model, sections, physics prior, speed-carry costs, chart | `course_model.py COURSE.xlsx OUT_DIR --target-time 71.3` |
| `index_video.py` | One pass over a whole video: per-frame 27×48 grey thumbnail, shot-change score, mean colour (~330 MB for 2h22m). Run spans in parallel | `index_video.py VIDEO /tmp/idx/c0 --start 0 --dur 2860` (×3 in parallel ≈ 10 min) |
| `find_runs.py` | Finds every live run by sliding one reference run over the index (speed ratio ±8%, ±1.5 s per frame); writes candidates + a 1 Hz "index map" | `find_runs.py /tmp/idx 744.6 815.6 runs.json --min-score 0.30` |
| `sg_align.py` | Super-G: push-off transfer from hand-read start-gate runs (leave-one-out check), whole-run alignment v1 and v2 (`align_run2`: no constant-gap bias, ambiguity weighting, robust smoothing) | `sg_align.py /tmp/idx runs.json manual.json out.json` |

**Figures:**
- `01_*` Super-G overview
- `02_*` run structure
- `03_*` start detection
- `04_*` finish + replay
- `05_*` audio
- `06_*` Super-G alignment
- `07_*` course profile + speed prior
- `08_*` Downhill overview
- `09_*` Downhill graphics layout
- `10_*` Downhill alignment matrix
- `11_*` **Downhill gap validation + live speed**

**Data:**
- course table;
- Super-G cut list and alignment;
- Downhill per-frame OCR (both runs), run JSONs (start, official times, live speed), alignment, validation.

---

## 8. Risks and open questions
- **Disk:** ~12 GB free with both videos present. Keep intermediates small. A full-video fingerprint dump is ~0.8 GB per video at 96×54.
- **OCR coverage:**
  - the finish time sits in the clock box for only ~0.4 s (it's caught, but a second crop on the name bar would be more robust);
  - the live-speed gauge covers ~19% of a run;
  - occasional misreads get through (one stray 94 km/h reading); filter by physics (speed change limits).
- **Alignment validation is n = 1 pair.** Scale it up before quoting accuracy in the product.
- **Super-G finish precision** when the finish line is out of frame. Calibrate the "stand-up" offset on Downhill runs, where the official finish is known.
- **The Angle column's meaning** in the sheet is unknown, and the **71.3 s** calibration time is rough (replace it with the official bib 3 time).
- The Downhill graphics could be used in a way that judges see as "just copying the TV". Make the added value obvious: continuous gap between splits, section insights, cross-race comparisons, and validated estimates on the clean Super-G.

## 9. Plan to Nov 30
- **Days 1–2:** Downhill full run index by OCR (every racer: bib/name, start, splits, finish, speeds); Super-G run index by shot detection + start/finish detection.
- **Days 3–5:** Cloudflare skeleton (R2 clips + Workers app + D1); Downhill comparison view with official anchors.
- **Days 6–9:** production alignment (anchored + physically smoothed); validation on 10+ Downhill pairs; Super-G gate passages (semi-automatic) → `Δs/Δt` speeds and the gate overlay.
- **Days 10–12:** overlays, charts, coaching summaries, uncertainty labels.
- **Days 13–16:** polish, demo script, approach write-up, submission.

## 10. Super-G pipeline status (2026-11-15)

Visual progress page (Chinese): `../archive_reports_for_me/sg_progress_zh.html`. Data: `data/sg_runs_and_starts.json`, `data/sg_alignment_v2_bibs10-9-28_vs_bib6.json`. Figures `12_*`–`14_*`.

1. **Index** (`index_video.py`): 256,361 frames in 10 min (3 parallel spans).
2. **Runs** (`find_runs.py`, bib 3 as template): 32 diagonal streaks = **31 live runs** + the winner's full replay at the end of the show. The race was stopped after 31 starters (wind), so run k = bib k (start order). Checked on screen: bibs 3, 9, 25, 28 are readable; the leader box before the last group shows bibs 10, 6, 9. Three groups (1–14, 15–24, 25–31) separated by weather holds of ~28 and ~16 min. Runs 14, 27, 31 stop matching half-way (possible DNFs, unconfirmed).
3. **Push-off**: read by eye on 4 runs with a start-gate camera (3: wand close-up 744.63 s; 6: ramp side view 1059.45; 11: 1584.90; 28: view from behind 5828.47). Others: the first 1–6 s after the start (wide start shot + first course camera) are aligned at 29.97 fps to each hand-read run and the push-off is carried over (median of 4). **Leave-one-out error: 0.056 s mean absolute** (max 0.075). Unreliable (start view not broadcast or references disagree >0.3 s): bibs 4, 12, 18, 19, 20, 24, 26.
4. **Alignment** vs bib 6 (Kriechmayr, 1:06.77). Official gaps from published results: bib 10 Møller +0.56, bib 9 Haaser +1.03, bib 28 Radamus +1.62 (bibs 9/10 deduced from the leader box and the Norwegian flag on bib 10's helmet).
   - v1 failed on tight close-ups against white snow (the director used close-ups for one racer and wide shots for the other) and gave physically impossible swings (e.g. bib 28 "3.7 s ahead" mid-course).
   - v2 (`align_run2`): curves are plausible (max |d gap/dt| ≤ 0.08 s/s), but with a **free finish the final gap is under-estimated by 0.25–0.43 s** (+0.31/+0.60/+1.30 vs +0.56/+1.03/+1.62). Cause not yet found. Current rule: pin the finish to the official time.
   - With the finish pinned, the section split of the gap is still **unvalidated** (no official SG intermediate times yet), and the rise in the last section is partly the pinning absorbing the free-end bias.
5. **Next**: find the free-end bias (multi-reference alignment); validate on 10+ Downhill pairs (official splits on screen); hand-read the 7 unreliable starts; get the FIS start list to name all bibs (the FIS PDF server returned 502 on 2026-11-15).
6. **Start checker / comparison player** (`../app/`, see the root README). It is fed by:
   - `app/data/runs.js`: runs, predicted starts and v2 alignments of all 30 runs against bib 6;
   - per-run clips cut with `prototypes/make_clips.py`;
   - `app/serve.py`: Range-capable static server, annotation API, re-alignment API.
   Clip timing: the first frame of each clip has pts = 1 field. `clip_start` in runs.js already includes this offset, and it was verified against the source on bibs 3, 6 and 10 (correlation 0.9999). Alignments flagged as bad in the UI (min gap < −0.6 s, <12 % trusted, or last reliable match < 60 s): bibs 4, 13, 14, 19, 20, 22, 26, 27, 29, 31. These are mostly wrong starts or possible DNFs.

## 11. Super-G landmarks and the annotation player v2 (2026-11-15)

The user asked for a "space-time timeline": recognisable reference frames along the course, one track per racer, a coverage count per reference, and hand-picked moments. `prototypes/sg_landmarks.py` and `../app/` implement it. The dense alignment of §10.4 is no longer used by the app.

**Method** (`sg_landmarks.py`):
1. A landmark is half a second of footage (17 frames at 29.97 fps). Two half seconds are compared by the mean fingerprint similarity along the diagonal.
2. Every 0.1 s of every run is a candidate. All 31×30 run pairs are matched (79 s). A hit needs score ≥ 0.62, a margin ≥ 0.05 over any peak more than 0.7 s away, a cycle check (the match also works backwards), and no camera cut inside the window.
3. Greedy selection: take the candidate found in the most runs, reserve ±2.5 s around its hits, repeat while a candidate still covers ≥ 8 runs.
4. Consistency per run (`resolve`): similar-looking places a few seconds apart caused confident but wrong hits (offsets of −3 s or +8.5 s). For each run, up to 8 peaks per landmark are kept and a dynamic programme picks the chain whose offset to the other racers changes slowly along the course.

**Results** (`data/sg_landmarks.json`):
- 22 landmarks between 1.7 s and 68.7 s. Coverage ranges from 8 to 28 of 31 runs; the mid-course is the weakest because the director's camera choice varies most there.
- **Replay check:** the winner's live run against his full replay gives a spread of 0.014 s over 15 landmarks. The matching itself is precise on identical footage.
- **Timing noise between racers: about ±0.27 s per hit** (robust spread of each hit around the line through its neighbours; 0.1–0.5 s depending on the landmark). The likely cause is that the camera operator frames each racer a little differently. Tracking the racer inside the frame is the next step to reduce it.
- **Against official finish gaps:** at the last landmark (finish area, about 0.3 s after the line) the gaps to the winner are +0.38 / +0.82 / +1.75 for bibs 10 / 9 / 28, against official +0.56 / +1.03 / +1.62. The errors are −0.18, −0.21 and +0.13 s.
- **Start estimates from landmarks** (`starts` in the JSON) for the runs whose start was not broadcast: bib 19 → 3947.85 s (the earlier prediction was 12 s late), bib 20 → 4029.23, bib 26 → 5667.98, each ±0.5–0.7 s. For bibs 4, 12, 18 and 24 the landmark estimate agrees with the earlier prediction within 0.1 s.
- Runs 14, 22, 27, 29 and 31 stop producing hits part-way down, which fits the possible DNFs.

**Start camera views** (`data/sg_start_views.json`, classified by eye): start-wand / lower-leg close-up 4/31 (bibs 3, 11, 13, 23), side view 1 (bib 6), from behind 3 (bibs 5, 22, 28), wide shot only 20, start not broadcast 3 (bibs 19, 20, 26). Automatic matching of the wand close-up failed (it found only the source run), because the legs fill the frame and the close-up appears at different moments relative to the push-off.

**Hand-picked moments** (`locate_moment`): the moment's course position is read from the source run's landmark map, the expected time in every other run from that run's map, and the search is limited to about ±1.2 s around it. Example: "through the STIFEL arch" (winner, 59.5 s) was found in 14 runs, with 4 more uncertain.

**App v2** (`../app/index.html`, `../app/serve.py`): two independent players (own timeline, frame stepping, mute, start check), optional linking by course position (piecewise linear between shared landmarks) or by elapsed time, the landmark timeline with 31 tracks, a detail panel with every racer's frame at the selected landmark, and moment picking. Tested with headless Chrome over the DevTools protocol: stepping, mute, linking, scrubbing, moment save/delete, start save/reset.

### 11.1 Delayed start replays and the start criterion (2026-11-16)

The user corrected four starts in the app (bibs 18, 19, 20, 26). Checking them against the landmarks showed two things.

**Delayed start replays (bibs 19, 20, 26).** For these runs the real start was not broadcast live, because the feed was still on the previous racer. The director then showed the start as a **delayed replay, 14–21 s after the real start**, and returned to live with a white-burst transition that skips about 15–20 s of the run (`figures/15_*`: start house exit, first turn, then suddenly the place normally reached after ~20–25 s).
- The user marked the replayed push-off (3968.51 / 4043.37 / 5683.83 s). These are stored as `replay_shown` in `data/sg_start_views.json`; they are not start times.
- Evidence against using them as starts: the finish-area landmark would be reached 46.3 / 53.8 / 51.8 s after the mark (the winner needs 67.2 s), and the start intervals would be 101 / 75 / 64 s instead of the regular ~80 s of that group.
- The landmark estimates (3947.8 / 4029.2 / 5668.0 s, ±0.5–0.7 s) give intervals of 80.1 / 81.4 / 78.6 s.
- For all other runs the predicted start and the landmark estimate agree within 0.2 s, so no other run has this problem.
- `sg_landmarks.py` now records a hand-set start that is more than 3 s away from the landmark estimate in `start_conflicts` and keeps it out of the medians. The app shows a conflict warning on such a run.
- 2026-11-23: the user chose to restore these three starts to the landmark estimates. Their hand marks were removed from `data/sg_start_annotations.json` (they remain in `replay_shown`), and `start_conflicts` is now empty.

**Start criterion (bib 18).** Program and hand-read starts use the moment the lower leg goes through the start wand, which is when the official clock starts. The user's mark for bib 18 is 0.6 s earlier than the program's. Next to a hand-read reference (`figures/16_*`, bib 6) the program's time reproduces the reference sequence (in the door at +0.2 s, just outside at +0.5 s), while the user's mark corresponds to the racer beginning to move. A different criterion for one racer shifts that racer's whole gap curve, so one criterion has to be used for everyone. The app flags it as a soft warning (more than 0.4 s from the landmark estimate).
