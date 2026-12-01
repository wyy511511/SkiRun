# Hosting on Cloudflare

The site is one Worker with Static Assets and one R2 bucket. Nothing runs at request time except reading files.

| Part | What it does |
|---|---|
| Static Assets (`.generated/public`) | The player page, the data of each race page, the report |
| Worker (`src/worker.mjs`) | Serves clips and thumbnails from R2 with HTTP Range support, and the read-only API. Every write request gets 405 |
| R2 bucket `alpine-telemetry-demo-media` | Per-run clips (MP4) and precomputed thumbnails (JPEG) |

Pages:

| Path | Content | R2 key prefix |
|---|---|---|
| `/` | Super-G, 31 athletes (`app/data`) | none |
| `/downhill/` | Downhill, 64 athletes (`app/downhill/data`, built by `analysis/pipeline/export_coach.py`) | `downhill/` |
| `/dh/` | Frozen blind-test output, ten runs (`app/dh/data`) | `dh/` |
| `/report.html` | Method and benchmark (`report_en.html`) | |
| `/zauchensee.html` | Results of a third race (`case_zauchensee.html`, built by `analysis/pipeline/export_case.py`). Numbers only: its video is not packaged, it plays from the rights holder's embedded player | |

All three race pages are the same file, `app/index.html`. The page asks `api/capabilities`; on this read-only site it keeps start corrections in the visitor's browser and hides "Mark this moment", which needs the local Python server.

## Files

- `prepare.py` builds `.generated/`: pages, data, and the list of media objects. It adds names, results and average speeds from the official result documents, and extracts the thumbnails the pages will ask for.
- `upload.py` prints the upload plan; `--local` seeds Wrangler's local R2, `--remote` uploads (`--jobs N` in parallel, `--prefix downhill/` for one data set).
- `src/worker.mjs`, `wrangler.jsonc`: the Worker and its bindings (`ASSETS`, `MEDIA`). No account id or secret is in the repository.
- `test/worker.test.mjs`: Worker tests (ranges, conditional requests, missing objects, read-only API, path prefixes).
- `verify-package.mjs`: offline check of the built package against the Worker code.
- `test/browser/site-check.mjs`: end-to-end check in headless Chrome (playback, jumps, frame steps, linking, every thumbnail).
- `test/browser/stream-check.mjs`: how the page behaves while a clip loads and after; `--mbps 10 --rtt 40` limits the connection.
- `test/browser/calib-check.mjs`: start correction on the hosted site (set, reload, reset).
- `test/browser/marks-check.mjs`: the guide (eleven steps, two of them with the guide's own pointer clicking), the gap chart (line, band, official intermediate times, click to seek), the help boxes, the coloured landmark panel, landmarks by hand (add, set for another athlete, open an athlete at a landmark, reload, delete), and the automatic retry of a video that fails to load. Pass `noshots` on the Downhill pages.
- `smoke.py`: HTTP checks of a deployed site.
- `validation.md`: the deployment record. `architecture-notes.md`, `rollout-checklist.md`, `api-audit.md`: earlier planning notes (Chinese).

## Build, check, deploy

Needs Node 22, Python 3 with numpy, ffmpeg, and the clips in `app/clips/`, `app/downhill/clips/` and `app/dh/clips/`.

```sh
cd deploy/cloudflare
npm ci
python3 -I prepare.py --thumbnails      # all 31 Super-G runs; --bibs 6,10 publishes a subset; --out .generated/trial builds a trial copy and leaves the package to deploy alone
npm test
npm run verify
python3 -I upload.py                    # plan only

npx wrangler login
npx wrangler r2 bucket create alpine-telemetry-demo-media
python3 -I upload.py --remote --jobs 6
npx wrangler deploy
python3 -I smoke.py https://YOUR-WORKER.YOUR-SUBDOMAIN.workers.dev
```

Browser checks against any base URL:

```sh
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless=new --remote-debugging-port=9333 --autoplay-policy=no-user-gesture-required about:blank &
node test/browser/site-check.mjs   https://YOUR-WORKER.YOUR-SUBDOMAIN.workers.dev /tmp/shots
node test/browser/stream-check.mjs https://YOUR-WORKER.YOUR-SUBDOMAIN.workers.dev/downhill
```

## Things learned while deploying

- R2 has to be enabled once in the dashboard (it asks for a payment method). For a few minutes afterwards the API answers `code: 10042`.
- If the account has no workers.dev subdomain, a non-interactive `wrangler deploy` registers one. A new subdomain needs a few minutes before its certificate works.
- After `wrangler deploy`, old and new versions answer in turn for some tens of seconds. Confirm the new version is being served before testing.
- Cloudflare answers the default `Python-urllib` client name with 403, so `smoke.py` sends its own User-Agent.
- Static assets are limited to 25 MiB per file and do not answer Range requests, so the clips go to R2.
- Do not keep a promise in a module-level cache. The Worker used to keep the promise of the run-list read and share it between requests. When the browser cancelled the request that had started the read (it cancels a video request on every jump), every later media request of that data set on that isolate got 503 until the isolate was replaced. Only finished values are kept now, and `test/worker.test.mjs` has two tests for it. A cancelled request cannot be reproduced with `wrangler dev`; it needs the deployed Worker.
- `observability` is on in `wrangler.jsonc`, and the Worker logs the reason of every 503 with `console.error`. `npx wrangler tail` shows them live; the dashboard keeps them for a few days.

## Video loading

A clip is streamed first, so a picture appears at once, and downloaded whole into memory in the background (`?whole=1` keeps that request apart from the `<video>` element's own). A strip under each video shows the progress. When the download is complete the player moves onto the in-memory copy, on the same frame, and from then on jumps and frame steps make no request. The download is cut and later resumed with a Range request whenever a player that still streams needs the line. Media responses carry `Server-Timing` (manifest, R2 head, R2 get).

Loading is still slow before the download completes; the numbers are in `validation.md` and in section 6 of the report.

## Cost

Within the free allowances at this size: Workers Free (100,000 requests a day), static assets, and R2 (10 GB-month of storage, no egress fee).

`robots.txt` only asks crawlers not to index the site; it is not access control. To restrict access, put Cloudflare Access in front of the Worker.
