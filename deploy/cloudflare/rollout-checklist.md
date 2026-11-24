# Cloudflare demo rollout checklist

Audit date: 2026-11-17. This is a read-only audit of the existing local player and a proposed acceptance plan. It does not assert that a Cloudflare deployment or upload has happened.

The smallest coherent public demo is the existing Super-G comparison for bib 10 and bib 6, with frozen analysis, precomputed thumbnails and no shared writes. Keep the current local annotation player for editing. This first deployment demonstrates playback and alignment; it is not yet the complete challenge entry because the audited UI has no Downhill workflow or athlete-speed overlay.

## Verified local inventory

| Asset | Exists | Bytes | Purpose |
|---|---|---:|---|
| `app/index.html` | Yes | 54,582 | Existing player UI and browser-side comparison |
| `app/data/runs.js` | Yes | 119,246 | 31 runs, reference, timing and clip paths |
| `app/data/landmarks.js` | Yes | 30,884 | 22 automatically found landmarks and starts |
| `app/data/start_views.js` | Yes | 1,247 | Start-camera and delayed-replay classification |
| `app/clips/sg_bib06.mp4` | Yes | 41,336,830 | Vincent Kriechmayr, reference/winner, 105.690 s clip |
| `app/clips/sg_bib10.mp4` | Yes | 36,803,898 | Fredrik Møller, runner-up, 105.369 s clip |
| Both recommended clips | Yes | 78,140,728 | About 74.52 MiB combined |
| All 31 local clips | Yes | 1,182,143,121 | About 1.10 GiB; not needed for first public demo |
| `analysis/data/sg_start_annotations.json` | Yes | 753 | Optional frozen start-review snapshot |
| `analysis/data/sg_moments.json` | Yes | 2,146 | Contains M2, bib 6 at source time 1118.95 s |
| `analysis/cache/thumbs` | Yes | 608 files | Existing cache; audit did not validate every image |

The current default A is bib 10 and default B is bib 6. The two runs have 11 shared hits classified `ok` or `src`: L01, L04, L06, L07, L08, L16, L17, L19, L20, L21 and L22. L22 is explicitly a post-finish view, not a finish crossing measurement. The classifications are algorithm outputs, not independent validation of timing accuracy.

Additional locally present candidates, if a third example is useful: bib 3 is 36,127,302 bytes, bib 9 is 40,207,981 bytes, and bib 28 is 37,956,083 bytes. Do not include them before the two-run demo works.

Videos and `clips/` are ignored by Git. A repository-only deployment will not contain these assets. Keep clips out of the Git repository and include an explicit media-upload manifest in the deployment process.

## Required changes for a read-only public build

- [ ] Export a separate public build; preserve `app/` as the local annotation workflow.
- [ ] Filter run selectors, rows, hash targets and reference selection to the uploaded bibs. Set A=10 and B=6 explicitly.
- [ ] Make unknown or unavailable `#bib=` values fall back to a valid uploaded run.
- [ ] Freeze reviewed annotations and moments in small JSON resources. In read-only mode ignore existing `sg-start-checks-v1` localStorage so a previous private edit cannot alter the shared demonstration.
- [ ] Filter landmark hit lists and any retained moment hit lists to the demo set. Remove empty items and recompute visible coverage counts for two runs.
- [ ] Produce thumbnails before upload and replace `/api/frame` with immutable image URLs or a strict manifest lookup. Do not perform arbitrary on-demand frame extraction in the public demo.
- [ ] Retain original landmark thumbnail sources by baking their images locally, or replace each source bib/time with an available demo hit. Original sources span bibs 2, 4, 5, 6, 7, 11, 13, 15, 16, 17, 21, 22, 24, 27 and 28; copying only two videos without this change breaks images.
- [ ] Bake the 160 px overview, 480 px landmark detail, and 240 px per-run detail/start images actually used by the reduced demo. The start-detail image time is `startOf(run) - 0.15` unless a replay marker applies.
- [ ] Replace local-server status/error copy with an accurate public-demo status. Do not display project file paths or promise local-file saves to viewers.
- [ ] Disable annotation confirmation, corrected start, unseen, reset, pin/save moment and delete controls. Disable the Enter shortcut too. Read-only browser calculations, scrubbing and changing comparison mode remain usable.
- [ ] Enforce read-only behavior on the server as well as the UI. Unknown API paths must return an API 404, not the app HTML fallback.

## Existing API audit

| Route | Existing behavior | Public demo decision |
|---|---|---|
| `GET /api/annotations` | Reads local JSON | Serve frozen JSON or replace with static data |
| `POST /api/annotations` | Updates/resets shared starts; no authentication | Reject with 405 and `Allow: GET, HEAD` in first public build |
| `GET /api/moments` | Reads local JSON | Serve frozen filtered JSON |
| `POST /api/moments` | Saves a moment, searches local frame index, or deletes a moment; no authentication | Reject with 405; never expose unauthenticated shared mutation/compute |
| `GET /api/frame` | Runs local ffmpeg and writes a thumbnail cache | Precompute and serve a manifest-bound image; no arbitrary extraction |

No distinct `/api/realign` endpoint exists in the audited `serve.py`. Browser alignment changes follow start edits, while moment creation calls `locate_moment`. If a subsequent branch introduces a recomputation endpoint, classify it as a protected write/compute operation before public exposure.

`serve.py` binds to loopback and uses Python's HTTP server, local files, ffmpeg subprocesses and a NumPy frame index. Deploying its source as a static asset does not provide these services. Keep heavy analysis offline for this phase; the online Worker only delivers immutable results and video bytes.

## Cloudflare delivery decision

Use a small Worker/static frontend and R2 video objects for the first deployment if R2 is available. A same-origin `/clips/<allowlisted-name>.mp4` route can read R2 and avoid cross-origin media configuration. It must stream the response and correctly implement Range and HEAD behavior. Serving via a configured R2 domain is another option, but validate its media headers and origin policy.

Both selected clips exceed the 25 MiB individual static asset limit in [Workers limits](https://developers.cloudflare.com/workers/platform/limits/) and [Pages limits](https://developers.cloudflare.com/pages/platform/limits/). They cannot be uploaded unchanged as static assets.

As of the audit, [Workers Static Assets limitations](https://developers.cloudflare.com/workers/static-assets/billing-and-limitations/) explicitly say Range requests return the full file with status 200 rather than 206. Therefore transcoding a clip below 25 MiB does not by itself prove acceptable seeking. R2's [Workers API](https://developers.cloudflare.com/r2/api/workers/workers-api-reference/) supports ranged reads; the response route still needs correct status and headers.

If R2 provisioning cannot yet proceed, a locally tested public-build package is useful progress, but do not call it deployed. A separately compressed small static-video experiment is acceptable only after cold-load and seek behavior has been measured. Never overwrite the original clips. Re-encoding or trimming requires preserving or recalculating the source-time mapping and checking frame correspondence.

## Staged acceptance

### Stage 1 Local package

- [ ] Package contains only required frontend files, selected metadata, selected thumbnails and an explicit video manifest. No source broadcasts, private credentials, `.env`, frame index or Python cache are included.
- [ ] Every referenced file exists. All selectable runs have uploaded-media entries. All thumbnails resolve without ffmpeg.
- [ ] `clip_start`, `clip_dur`, frame rate and source timestamps remain consistent. The original data uses `60000/1001` fps and documents a one-frame PTS adjustment; do not replace `clip_start` with `clip_cut`.
- [ ] Both players load in a fresh browser. Play, pause, frame-step, arbitrary seeks, same-time mode and same-position mode behave as labeled.
- [ ] Read-only display uses the frozen data every time. Annotation buttons and keyboard actions cannot alter it.

### Stage 2 Local Worker contract

- [ ] Both videos support `HEAD`, ordinary `GET`, `Range: bytes=0-1023`, open-ended and suffix ranges; return correct `Content-Type`, `Content-Length`, `Content-Range` and `Accept-Ranges` where applicable.
- [ ] Unsatisfiable ranges return 416. Unknown clip names return 404. No directory listing or unrestricted R2 key proxy is exposed.
- [ ] POST/PUT/PATCH/DELETE to mutation routes are rejected server-side; a hidden button is not the control.
- [ ] No expensive frame extraction or frame-index search runs on untrusted requests.
- [ ] Browser network panel has no failed clips, broken image requests, localhost URLs or API responses containing the app's HTML.

### Stage 3 Remote smoke check

- [ ] Confirm the intended Cloudflare account/project and media destination before uploading. This audit created no remote resources.
- [ ] Upload just bib 6 and bib 10 plus their derived read-only assets; retain the manifest and published version identifier.
- [ ] Open the deployed URL in a fresh browser session and on a second device/network. Verify cold playback and a late-race seek before the entire clip has downloaded.
- [ ] Verify both comparison modes and a shared landmark jump after seeking backward and forward.
- [ ] Confirm Range behavior on the deployed origin, not only the local emulator. Verify cache does not mix partial and full responses.
- [ ] Confirm disabled writes return the intended code on the deployed origin and cannot be invoked through the Enter shortcut.
- [ ] Record exactly what was demonstrated: Super-G two-run alignment, elapsed time and approximate gap. Do not claim speed estimation or Downhill support until those features are present and verified.

### Stage 4 Broader challenge entry

- [ ] Add a validated Downhill pair using video-based events and no Super-G map dependency.
- [ ] Add speed only with an identified measurement or calibration source, explicit estimated/interpolated labels and meaningful validation. Missing DH speed remains a substantive gap against the challenge target, even if honestly labeled.
- [ ] Add segment gain/loss and clickable evidence summaries. Separate cumulative gap from incremental loss.
- [ ] Validate timing against independently reviewed landmarks and official checkpoints where available. Avoid presenting correlated visual-matching confidence as timing accuracy.
- [ ] Reintroduce annotation only after authenticated write access, per-user/session ownership, validation, rate limits, persistence and recovery exist. Preserve the stable read-only judging example.

## Low-risk technical depth

The existing code already has more than a manually drawn chart: reusable per-run source-time mapping, shared visual landmarks, monotone piecewise interpolation, start-source classification, delayed-replay warnings and two synchronization modes. A reproducible export, a source/confidence inspector and an independent anchor-error report would make that capability reviewable without adding a high-risk online model. Stronger visual claims still need independent validation: repeated camera views are not automatically the same physical skier position.
