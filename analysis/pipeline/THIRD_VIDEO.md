# Third video: a web copy of another race

Run on 2026-11-30 (deadline day), after the Downhill blind test had been scored. The question: what happens when the
pipeline meets a video it was not built or tested on, from another venue, another director, another kind of file.

## The video and the answers

| | |
|---|---|
| Race | Audi FIS Ski World Cup, women's downhill, Zauchensee (AUT), 10 January 2026. Shortened course (2,160 m, winning time 1:06.24). 57 started, 55 finished, bibs 17 and 20 did not finish. One hold of about 27 minutes |
| Video | The live stream on the federation's own YouTube channel ("Ski & Snowboard World Cup"): <https://www.youtube.com/watch?v=FyRPOEzNbWw>. 2 h 25 min 40 s, 1920x1080, **30.00 fps progressive**, 2.5 Mbps, video only |
| Where it is | On the local disk only. It is not in the repository, no clip was cut from it and no picture of it is hosted. Only numbers are kept |
| Results page | <https://alpine-telemetry-demo.alpine-telemetry-cloudflare-demo.workers.dev/zauchensee.html>: the landmark table, the starts by the clock and the official results, with a gap chart for any two athletes. The pictures come from the federation's own video in its own (embedded) player, loaded when the visitor asks. Built by `analysis/pipeline/export_case.py` |
| Answers | The official result document from fis-ski.com (start list, final and intermediate times), parsed by `score/fis_official.py` into `analysis/data/official/zau_2026-01-10_official.json`; and the clock the broadcast shows, read by `score/clock_scan.py` |

## Rules

- Thresholds as frozen for the Downhill blind test. One change was made before the run, because without it the run
  would have been meaningless: the indexer resamples a source that is not 29.97 fps (pitfall 1).
- No person and no model looked at a frame. The clock is read by cropping a fixed box and passing it to tesseract.
- The result document was looked up while the video was downloading, after that one change. Nothing in the pipeline
  takes it as input.
- After the first attempt was scored, a `prune` stage was added to the pipeline. Both results are reported.

## Result

Scored with `score/score_dh.py`; numbers in `analysis/data/score/zau_score_first_attempt.json` and `zau_score.json`.

| Question | First attempt (frozen thresholds) | With the `prune` stage |
|---|---|---|
| Entries listed | 66 | **55** |
| Real runs found | 55 of the 55 runs the broadcast shows with a clock. The two athletes who did not finish are not listed | the same |
| Runs listed twice | 10 | 0 |
| Replay listed as a run | 1: the winner's run, shown again at the end | 0 |
| Reference picked (fastest by its own estimate) | the replay | the winner, bib 6 |
| Start time, automatic | **8.3 s late** (6.6 to 11.7). After removing that offset: 0.37 s mean, 0.19 s median, 51 of 55 within 1 s | the same |
| Same place on the course, with exact starts, at official timing points that lie between landmarks | **0.14 s** mean (median 0.08, nine in ten under 0.26, worst 2.26; 123 comparisons against the winner). 0.15, 0.18 and 0.24 s with three other reference athletes | the same |
| The same, at timing points outside the landmarks | 0.26 s (93 comparisons) | the same |
| Gap as it would be shown, with the automatic starts | 0.41 s mean, 0.21 s median | the same |
| No alignment at all | 0.79 s | the same |
| Landmarks | 22, found in 6 to 58 of the 66 entries; own noise estimate 0.22 s | 22 |

Time on an 8-core laptop: download 4 min, index 3.6 min, runs 11 s, landmarks 13 min (while the clock reader was using
the same processor; 4 min on the Downhill video with a similar number of runs), clock reading 8 min.

**What it shows.** The idea carried over to another venue, another director and a re-encoded web copy: all runs found,
no false run after pruning, and places matched to 0.14 s. The weak point is the same as on the Downhill video: the
start. Without a clock or a manual mark the absolute start is seconds off, and differently on every broadcast (0 s on
Super-G where it was learned, 17.5 s on Downhill, 8.3 s here).

## Pitfalls met, and what was done

1. **Frame rate fixed at 29.97.** `index_video.py` counted frames at 29.97 per second whatever the file said. Both
   challenge videos are 29.97 (interlaced), so it never showed. This file is 30.00: every time would have drifted by
   0.1 %, 8.7 s over the broadcast, and a 25 or 50 fps file would have been unusable. *Fixed before the run:* a source
   with another rate is resampled to the 29.97 grid. The clock reader had the same assumption and now takes the rate
   from the file.
2. **Sparse keyframes.** The clock reader read keyframes only: one per second in the challenge videos, no decoding of
   other frames. A web copy has a keyframe every 4 to 7 s, too few to see the clock start or stop at a timing point.
   *Fixed:* `clock_scan.py --every 0.5` decodes everything and reads two pictures per second (8 min for this video).
3. **Runs listed twice: 10** (2 on the Downhill video). A second, weaker match of the same run, 3 to 17 s later, with 1
   to 5 landmarks where the real entry has 9 to 15. *Fixed in `prune`:* two entries whose start estimates are closer
   than 30 s are one run and the weaker goes; then again with a limit taken from the broadcast itself (0.7 of the lower
   quartile of its start intervals), which also removes the Downhill entry that sat 54 s after its run. Real start
   intervals were never under 0.96 of that quartile in the two races with a clock.
4. **A replay listed as a run, and picked as the reference.** The winner's run is shown again at the end of both the
   Downhill and this broadcast. The existing replay rule compares pictures and missed both. *Fixed in `prune`:* a replay
   passes every landmark after the same delay as the run it repeats. Here the delays agree to 0.022 s over 12
   landmarks, on the Downhill video to 0.011 s; the closest pair of different athletes differs by 0.155 s. After
   pruning the reference is the real winner.
5. **The start is seconds late, by a different amount on every broadcast.** Not fixed: the automatic start marks where
   the shared camera sequence begins, not the push-off. A broadcast clock (read by a script) or a manual mark on the page
   is needed. With exact starts the gaps are in the 0.14 to 0.28 s class on all scored videos.
6. **Athletes who do not finish are not listed** (2 here, 3 on Super-G). The method looks for the full camera sequence.
7. **Getting the official document by script.** The `medias*.fis-ski.com/pdf/...` addresses that a web search returns
   answered 502. The attachment links in the race page's HTML worked. The parser listed the two non-finishers twice,
   because this document repeats that list; fixed.
8. **The download tool was two years old** and the site no longer answered it; a current version was installed in a
   scratch environment.
9. **Same graphics, by luck.** The clock sits where it sat in the Beaver Creek broadcast (same season, same graphics
   package), so the fixed crop box worked. Another package needs its clock found first; that step does not exist.
10. **Cost of the landmark stage** grows with the square of the number of entries: 12 minutes for 66 entries on a busy
    machine. Pruning double listings before that stage would save time; it is done after it for now.

What did not cause trouble: the shortened course (the run length is measured, not assumed), the 27-minute hold, 30
frames per second instead of 60 fields, and a bitrate of 2.5 Mbps.

## What `prune` does to the earlier results

Applied to copies of the frozen outputs (the frozen files themselves are not changed):

| Video | Listed before | Removed | Left | Truth |
|---|---|---|---|---|
| Super-G | 28 | nothing | 28 | 31 started, 25 finished |
| Downhill | 67 | 2 second listings, 1 replay | 64 | 64 |
| Third video | 66 | 10 second listings, 1 replay | 55 | 55 finished |

## Not done

- No player page with clips was built from this video, because its pictures are not ours to publish. The results page plays the rights holder's own video instead; its player allows jumps and parallel playback, not frame steps or exact linking.
- No second run with tuned thresholds. The numbers above are the first attempt plus the `prune` stage.
- One web copy, one more venue, the same graphics package. A clean feed from another venue was not available.
- The worst alignment error (2.26 s at the first timing point of one athlete) was not looked into.

## Reproduce

```sh
python3 -I analysis/pipeline/auto_pipeline.py all VIDEO.mp4 WORK                  # index, runs, landmarks, prune
python3 -I analysis/pipeline/export_web.py WORK VIDEO.mp4 APP --prefix zau --no-clips
pdftotext -layout RESULTS.pdf RESULTS.txt
python3 -I analysis/pipeline/score/fis_official.py RESULTS.txt OFFICIAL.json
python3 -I analysis/pipeline/score/clock_scan.py VIDEO.mp4 CLOCK.csv --parts 5 --every 0.5
python3 -I analysis/pipeline/score/score_dh.py APP/data OFFICIAL.json CLOCK.csv SCORE.json
```

Kept in the repository: `analysis/data/auto/zau_*` (runs, landmarks before and after pruning, manifest, log),
`analysis/data/score/zau_*` (clock readings, both scores), `analysis/data/official/zau_2026-01-10_official.json`.
