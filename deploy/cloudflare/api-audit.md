# Cloudflare adapter contract

The adapter is an intentionally read-only version of `app/serve.py`. It does not execute Python, ffmpeg, or the frame-index alignment code. No write secret is needed because every non-GET/HEAD request is rejected with HTTP 405, including requests that present an Authorization header.

| Existing request | Deployment behavior |
| --- | --- |
| `GET /api/annotations` | Returns packaged `/data/initial-annotations.json`, preserving `{starts: ...}`. Missing or invalid snapshots return 503. |
| `GET /api/moments` | Returns packaged `/data/initial-moments.json`, preserving `{moments: [...]}`. |
| `POST /api/annotations` | 405 `read_only_demo`; no browser credential can enable writes. |
| `POST /api/moments` | 405, including both save/re-align and delete payloads. |
| `GET /api/frame?bib=6&t=...&w=240` | Looks up a precomputed R2 thumbnail. A missing thumbnail returns 501 `frame_not_precomputed`; it does not claim a job was queued. |
| `GET /clips/sg_bib06.mp4` | Streams the R2 object, but only when the exact clip path exists in the packaged `runs.js`. |
| `GET /api/capabilities` | Reports `mode: read-only`, writes false, alignment unavailable, frame generation false, and whether MEDIA is bound. |

Bindings and packaging

- `ASSETS`: Workers static-assets binding for the generated deployment directory. Package `index.html`, `data/runs.js`, `data/landmarks.js`, `data/start_views.js`, and the two initial JSON snapshots. The source Python server and private project files must not be in that directory.
- `MEDIA`: R2 bucket binding. Clip keys retain their relative URLs, e.g. `clips/sg_bib06.mp4`. Upload raw MP4/JPEG bytes, without a Content-Encoding transformation.
- Static files are served through an explicit path allowlist. Run records additionally limit clip access to the selected published subset. Unknown paths and unpublished clips return 404.
- Configure `run_worker_first` for `/api/*` and `/clips/*`, or for all requests. A static SPA fallback must not bypass the API or return HTML for missing video/JSON requests.

Thumbnail cache contract

Use the original source-video timestamp, not clip-relative time, for query parameter `t`. Use the same arithmetic as the local Python server:

```
fps = 60000 / 1001
k = floor((t - run.clip_start) * fps + 1e-6)
key = thumbs/b{bib padded to 2 digits}_{k}_{w}.jpg
```

Allowed widths are 160, 240, 320, and 480. Require `1 <= k <= floor(clip_dur * fps) - 2`. The local ffmpeg cache extracts at clip-relative time `(k - 0.5) / fps`. For example, `bib=6`, `clip_start=100`, `t=101`, `w=240` maps to `thumbs/b06_59_240.jpg`.

Only previews actually visible in the packaged demo need to be generated. Missing ones remain explicitly unavailable; this adapter does not search a different time or substitute another athlete's image.

Video HTTP behavior

- Full GET: 200 with a directly forwarded R2 ReadableStream.
- Single valid byte range: 206 with Content-Range and the actual byte count. Open-ended and suffix ranges are supported; invalid, empty, and multipart ranges return 416.
- HEAD: full-object metadata, no object-body read. Range is ignored for HEAD.
- ETag and date conditions: 304 or 412 as appropriate, preserving HTTP precondition precedence. Conditional headers are also forwarded to R2's native `onlyIf` check.
- `If-Range` is handled by the adapter because R2's conditional API does not implement it. A stale or weak validator causes a full response rather than a partial response.
- Ranges are passed to R2's native range option. No video `arrayBuffer()`, whole-file buffering, local slice, or transform is used in the Worker.
- Clips should be published as stable objects; do not replace their bytes while a user is seeking. A later deployment should use a new bucket/key version if replacing media.

Frontend adjustment needed in the generated copy

The existing source page assumes any successful initial GET means it is connected to the local Python server. It also updates browser state before a save request and does not check HTTP status for moment deletion. The generated cloud copy must therefore clearly say it is read-only and disable save, delete, and new-moment controls. Preserve playback, scrubbing, and viewing existing annotations. Do not put a write token in the frontend. The local source app can remain unchanged.

Validation

`node --test deploy/cloudflare/test/worker.test.mjs` runs without dependencies, a listening port, network access, or Cloudflare credentials. The test suite checks byte ranges, conditionals, streaming, selected-run access, read-only behavior, snapshot handling, thumbnail mapping, and unavailable storage/compute responses. These are adapter unit tests using R2/ASSETS doubles; they do not replace an actual deployed R2 seek check.

Reference: https://developers.cloudflare.com/r2/api/workers/workers-api-reference/
