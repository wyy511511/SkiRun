# 本轮实测记录

日期：2026-11-17。工作窗口始于 08:48:46 UTC；约 12 分钟完成研究、实现与以下检查。目标是准备自己的 Cloudflare 账号部署；没有创建真实远程资源。

## 通过

- `python3 prepare.py --thumbnails`：bib 6 + 10；前端 134,869 bytes；媒体 78,460,723 bytes；2 个 MP4、80 张缩略图，清单完整。
- `node --test test/worker.test.mjs`：34/34 通过，覆盖 Range、HEAD、条件请求、缺失资源、只读 API 与白名单。
- `node verify-package.mjs`：82 个真实媒体文件存在且大小一致；两个视频的 4 次实际字节范围匹配；80 张由界面数据推导的缩略图经 Worker API 返回并逐字节匹配；两份标注/时刻快照一致；两段 HTML 脚本语法有效；未发布 bib 被拒绝。此检查使用文件系统模拟 ASSETS/R2，不伪称真实 Cloudflare 环境。
- Wrangler **4.163.0** 已安装并锁定版本；`wrangler deploy --dry-run` 成功：读取 9 个静态文件，Worker 9.30 KiB（gzip 3.14 KiB），识别 MEDIA 和 ASSETS 绑定。
- `python3 upload.py` 默认仅输出计划：82 对象；不会自动上传。
- Python 三个脚本语法通过；Git 工作区只有新增的 `deploy/cloudflare/` 源文件；原 `app/` 未修改；构建产物、媒体与依赖被忽略。

## 环境限制与未完成验证

Wrangler 默认写入 `~/Library/Preferences/.wrangler` 被当前沙箱拒绝。仅执行 dry-run 时，使用工具支持的配置目录变量把临时配置放到可写临时目录后通过：

```sh
env XDG_CONFIG_HOME=/private/tmp/alpine-cloudflare-dryrun-config WRANGLER_LOG_PATH=.generated/wrangler.log WRANGLER_SEND_METRICS=false npx --no-install wrangler deploy --dry-run --outdir .generated/worker-build
```

随后尝试将 bib 6 视频导入 Wrangler **本地** R2 模拟器；运行时需要监听 localhost，被环境拒绝：`listen EPERM: operation not permitted 127.0.0.1`。因此没有把它记为本地真实 R2 / 浏览器播放通过；也没有改用远程上传代替这项本地验证。

真实 Cloudflare 账号绑定、R2 上传、Worker 发布、线上 smoke 检查、Chrome/Safari 播放与同步仍待执行。尚无已上线 URL。`README.md` 给出了完整步骤。

## 研究结论

最短有效尝试是只读 Workers + R2 演示；下一阶段才接 D1 写入，之后将 FFmpeg/搜索和 GPU 模型异步化。线上部署本身不会证明新三维模型有效，也不代表 DH、绝对速度或完整题目已完成。官方能力和费用来源见 `architecture-notes.md`。

## 2026-11-23 实际部署记录

本次由 Claude Code 会话执行。用户在场，确认了发布内容，并完成 Cloudflare 登录和 R2 开通。

- 构建：`python3 prepare.py --bibs 6,10,9,28,19 --thumbnails`；前端 150,283 bytes；媒体 203,501,311 bytes；5 个 MP4、132 张缩略图。
- 本地：`node --test` 34/34；`verify-package.mjs` 通过（137 个对象）。`upload.py --local` 导入本地模拟 R2 后，`wrangler dev` 预览通过 `smoke.py` 和无头 Chrome 检查 31/31。上一轮因沙箱限制没做成的本地真实播放验证，这次补上了。
- 远程：创建 bucket `alpine-telemetry-demo-media`；`upload.py --remote --jobs 4` 上传 137 个对象；`wrangler deploy` 发布 Worker `alpine-telemetry-demo`。
- 线上地址：<https://alpine-telemetry-demo.alpine-telemetry-cloudflare-demo.workers.dev>
- 线上检查：`smoke.py` 16 项通过；无头 Chrome 158 的 31 项检查全部通过。
  - 5 位选手的视频都能加载，跳转落在正确的帧。
  - 实时播放、单帧步进、「同一位置」和「同一时间」联动正常。
  - 132 张缩略图和研究报告页都能打开，没有失败请求和控制台报错。
  - 从这台 Mac 测得首页约 1.7 秒出画面，每次跳转约 0.2–0.7 秒。
- 上线后修正：
  - 加了站点图标，原先 `/favicon.ico` 返回 404。
  - `smoke.py` 发送自己的 User-Agent，因为默认的 Python 客户端名被 Cloudflare 以 403（error 1010）拒绝。
  - 只读版里被禁用的编辑按钮改为置灰显示。
- 未验证：Safari、手机浏览器、第二个网络环境。

## 2026-11-30 加入滑降盲测数据

- 构建：SG 5 位选手不变；DH 10 段（显示编号 4、8、16、23、30、38、45、52、60、67），10 个 MP4 和 191 张缩略图，共 669,824,146 bytes。媒体对象合计 338 个。
- 本地：`node --test` 36/36（新增两项，覆盖 `/dh/` 前缀和两套数据互不串）；`verify-package.mjs` 通过，经 Worker 代码核对 30 个视频分段和 323 张缩略图。这次没有做 `wrangler dev` 本地预览。
- 远程：`upload.py --remote --jobs 6 --prefix dh/` 上传 201 个对象，用时 84 秒；`wrangler deploy` 发布版本 `8e5f87b7`。
- 线上检查（无头 Chrome）：SG 页面 31/31；`/dh/` 页面 41/41，包括 10 段视频的加载和跳转、两种联动、全部缩略图，没有失败请求和控制台报错。
- DH 页面的检查关闭了截图：盲测期间不看 DH 画面。页面文字用 DOM 文本核对过。
- 未验证：Safari、手机浏览器。

## 2026-11-30 视频加载：整段下载和进度条

起因：用户反映线上看视频很卡，也看不出视频什么时候加载完。

改动前的测量（版本 `8e5f87b7`，这台 Mac，无头 Chrome，线上地址）：

- 连接复用后，每个视频请求要等 0.25–0.35 秒才有第一个字节，普通接口请求约 0.05 秒。`Server-Timing` 显示时间花在 Worker 里的两次 R2 查询上（head 65–170 毫秒，get 73–150 毫秒）。
- 不限速：Super-G 每次跳转等 160–404 毫秒（中位数 213），缓冲区约 2 秒。
- 限速 10 Mbps、延迟 40 毫秒：滑降页每次跳转等 556–1242 毫秒（中位数 737）；联动播放 12 秒里，跟随的播放器卡住 4 次、被重新定位 9 次。

改动内容见 `README.md` 的「视频加载方式」。发布了几个版本，最后是 `1d5b57a7`。

整段下载版本（`5f47ee15`，还没有让路逻辑）的线上检查：

- `stream-check.mjs`：Super-G 20/20，滑降 20/20。
- `site-check.mjs`：Super-G 32/32，滑降 42/42。
- Super-G：打开 0.9 秒出第一帧，4.4 秒后两段（78 MB）都在内存里；跳转等待中位数从 226 毫秒降到 11 毫秒。
- 滑降：1.2 秒出第一帧，13.6 秒后两段（176 MB）都在内存里；跳转等待中位数从 280 毫秒降到 14 毫秒。
- 切换前后是同一帧（暂停时画面指纹差 0.00）；播放中切换，时间不倒退，停顿约 2 帧。
- 滑降页的检查不保存截图。画面指纹是程序在浏览器里算的 64×36 灰度数值，只比较差值，没有人或 AI 看画面。

限速 10 Mbps 时发现的问题（滑降页，线上）：

- 两段 176 MB 要 168 秒才下完。下完后跳转等待 17 毫秒，联动不卡。
- 下完之前反而比改动前更卡：跳转等待中位数 1.9 秒（改动前 0.74 秒），联动播放 12 秒只前进 7.5 秒（改动前 10.8 秒）。原因是整段下载和正在看的画面抢带宽。
- 第一种补救（暂停读取下载流）不够快，在路上的数据还会占几秒带宽。
- 最后的做法是中断请求、空闲后断点续传。本地预览限速 6 Mbps（Super-G）：下完之前跳转等待中位数 353 毫秒（纯边播边下 570 毫秒），联动播放 12 秒前进 10.3 秒（纯边播边下 10.1–10.3 秒），跟随的播放器卡住 6 次（纯边播边下 3–5 次）。

最后一版（`1d5b57a7`）的验证范围：

- 本地预览不限速：`stream-check.mjs` 20/20。
- 没有做：这一版的线上浏览器检查、本地限速 10 Mbps 的完整检查、本地 `site-check.mjs`。用户要求停止检查，直接提交。
- 仍未验证：Safari、手机浏览器。新增的切换逻辑带了 5 秒超时的兜底（直接换源），这条兜底路径在 Chrome 里测过。

顺带修正：换选手后保持所选的播放倍速；关闭联动时去掉跟随播放器残留的速度微调。


## 2026-11-30 evening: English coach-facing version (records from here on are in English)

What changed: the player page is English only and has a first-visit guide, a menu on each video, a corner readout with time, gap, pace and official speed trap, coverage frames on the landmark pictures, and start correction that is kept in the browser on this read-only site. The site now has three race pages (`/` Super-G with all 31 athletes, `/downhill/` with all 64, `/dh/` the frozen blind-test output) and `/report.html`.

- Downhill clips were cut again, one per racer around the start that the broadcast clock gives (8 s before to 110 s after), at CRF 25: 64 clips, 2.3 GB, about 36 MB each (2.4 to 2.7 Mbps; the ten earlier clips were 51 to 90 MB). Cutting took 31 minutes with four workers.
- Build: `prepare.py --thumbnails` gives 31 Super-G runs (530 thumbnails), 64 Downhill runs (1,043), 10 blind-test runs (191); 1,869 media objects, 4.26 GB.
- Offline: Worker tests 37 of 37 (one added for `/downhill/` and `/report.html`); `verify-package.mjs` passed (210 video ranges, 1,764 thumbnails, 6 API snapshots).
- Upload: Super-G clips and thumbnails (1.18 GB) in about 10 minutes, Downhill (2.3 GB) in about 17 minutes, from a home connection.
- Deployed four times that evening; the last version is `011246f7` (two display fixes after the first look at the live Downhill page, then a corrected start note on the blind-test page).
- Live checks, headless Chrome, a scripted walk-through of each page (title, athlete menus, corner readout, coverage frames, picking athletes by menu, click and Shift+click, console errors):
  - Super-G: passed. 31 athletes with names and official results; readout shows time, gap and pace.
  - Downhill: passed, without screenshots. 64 athletes; readout also shows the official speed trap. At 30 s the page says bib 4 is about 2 % slower than bib 11 over that stretch; the official intermediate times give 2.6 %.
  - Blind-test snapshot: opens with its notice, no console errors.
  - `smoke.py` passed; `/report.html` and the new clip paths answer.
- Start correction (`test/browser/calib-check.mjs`), on the live Super-G and Downhill pages: setting a start one second late moves the start, resets the time readout and marks the athlete "set by you" (on Super-G the list also warns that the new start is 1.0 s later than the landmarks suggest); the correction survives a reload; Reset brings the published start back. Passed on both pages.
- Not done on this version: the full `site-check.mjs` and `stream-check.mjs` runs (their text checks were translated to English but the scripts were not re-run end to end), Safari, phones, and a second network.


## 2026-11-30 night: clips answered 503 after a cancelled request; landmarks by hand; guide with a walk-through

**The fault.** The project owner reported from the live Downhill page: "This video cannot be opened" together with "Full download failed (HTTP 503)", for several athletes, and Retry did not help.

- Cause: the Worker kept the *promise* of the run-list read in a module-level cache and shared it between requests. When the browser cancelled the request that had started the read (it cancels a video request on every jump, and the page cancels its own download when a player needs the line), the read was cancelled with it. Every later media request of that data set on the same isolate then failed and got the Worker's 503 (`storage_unavailable`), until the isolate was replaced. A retry lands on the same isolate, so it failed again.
- Evidence, on the live site before the fix, against the blind-test page (`/dh/`, the least visited data set): 40 rounds, each a new HTTP/2 connection, one request cancelled after 0 to 120 ms, then two normal requests on the same connection. In 5 of the 40 rounds both later requests got 503 with `storage_unavailable`, one second apart; in 4 of those 5 even the first request of the round got 503, so the isolate was already broken by an earlier round. `wrangler dev` does not show the fault: it does not cancel the Worker's request when the client goes away.
- Fix: only a finished run list is kept; a request that arrives before that reads the list itself. The Worker logs the reason of every 503 (`console.error`), sends `Retry-After: 1`, and `observability` is on. Worker tests: 39 of 39 (two added: the list is read by each request until one read has finished; a read that never finishes, or fails, does not affect later requests).
- The page also helps itself now: a video that fails to load is tried again after 0.6, 2.4 and 5.4 s, at the same place, before a message with a "Try again" button is shown.

**New on the page.**

- "Add landmark": the frame on screen becomes a landmark with a name and a picture taken in the browser. It appears in the picture row and on every athlete's track: exact for the athlete it was marked on, at the place the neighbouring landmarks imply for the others.
- "Set … here": with a landmark selected, the frame on screen becomes its place for that athlete. It works for automatic landmarks too and can be taken back. A place set by hand replaces the automatic landmarks within one second of it for that athlete; where both athletes are set by hand, the gap shown there is the marked one.
- With a landmark selected, a click on an athlete in the list opens that athlete at the landmark (Shift+click: right video); the other video goes to the same landmark.
- The guide has nine steps. The first lights up both videos. Step 5 clicks a landmark for the viewer (the start on the Super-G page, L22 on the Downhill page) so that both videos jump to it. Step 6 is about adding a landmark.
- All of this is kept in the visitor's browser (`localStorage`), one set per race page.

**Checks before deployment**, headless Chrome against a local Worker that served the new page and read clips and thumbnails from the real bucket (`prepare.py --out .generated/trial`, `wrangler dev` with the R2 binding set to remote):

- `test/browser/marks-check.mjs`: 27 of 27 on the Super-G page and on the Downhill page (no screenshots there). On the Downhill page the new landmark was on all 64 tracks (1 set by hand, 63 estimated); after setting it for the second athlete half a second later than estimated, the readout showed −0.5 s against an exact −0.517 s.
- `calib-check.mjs`: passed on both pages.
- `site-check.mjs` on the Super-G page: 83 of 84. The one failure was an outdated expectation in the script (it still expected bib 1 to be unpublished); corrected, not re-run in full.
- `stream-check.mjs` on the Downhill page: 20 of 20.
- `verify-package.mjs` on the package to deploy: passed (210 video ranges, 1,764 thumbnails).
- Not checked: Safari, phones, a second network, and the gain in accuracy from landmarks set by hand.

**Deployed** as version `6d6c6b82` (page and Worker together; no new media). **Live checks afterwards:**

- The cancelled-request probe again, 40 rounds each on `/dh/` and on `/downhill/`: every later request answered 206 (before the fix 5 of 40 rounds on `/dh/` ended in 503).
- `marks-check.mjs` on the live Super-G page and on the live Downhill page (no screenshots): 27 of 27 on both. `calib-check.mjs` on the live Downhill page: passed. `smoke.py`: passed.
- Not re-run on the live site: `site-check.mjs` and `stream-check.mjs` (both passed against the local Worker with the same page and the real media, see above).


## 2026-11-30, later that night: help boxes, coloured landmark panel, a guide whose pointer clicks

Asked for by the project owner after a look at the live Downhill page.

- A grey "?" next to each start label ("clock", "auto", "set by you" and so on) opens a list of what the labels mean, with the current one marked. The same list opens from the header of the athlete list. A "?" next to each athlete menu lists four ways to choose an athlete: the menu, the athlete list, a landmark's panel, a dot on the timeline.
- Landmark panel: a line at the top says what a click on an athlete does; reliable matches have a green bottom, unsure ones an orange bottom (instead of a dashed frame); a card shows "Open on the left at this place" under the pointer. The labels under the landmark pictures are coloured green, orange or grey as well.
- Guide, now ten steps: the first step labels the two videos ("LEFT · the athlete you choose", "RIGHT · the fastest run (the winner), by default") and names the left one first. In step 5 the guide's own pointer moves to a landmark picture and clicks it, and the light moves to the landmark's panel. In step 6 the pointer clicks the left athlete in that panel and both videos jump there. With "reduce motion" set, the pointer does not glide; it appears at its target and rests before the click.
- Checks: `marks-check.mjs` (34 checks now) against the local Worker with the real media: passed on the Super-G and the Downhill page; `calib-check.mjs` passed on Downhill; `site-check.mjs` 84 of 84 on Super-G. Deployed as version `c1ec6aaa`; `marks-check.mjs` passed on both live pages, `smoke.py` passed.
- The three screenshots the project owner sent show small Downhill pictures. They were used for interface work only (see "Who looked at what" in the README).


## 2026-11-30, late: a chart of where time is won or lost

Added after reading the judging criteria again ("ability to show where time was gained or lost", "clarity of the video overlay").

- Under the two videos, first thing in the lower part of the page: the gap of the left athlete to the right athlete along the course. It is the smoothed curve that already feeds "vs" in the corner of the video, drawn for the whole run up to the finish. Above the zero line = ahead. A stretch is green where the left athlete gains time, red where time is lost, grey where level. A grey band shows the typical error of the estimate (the landmark noise, 0.27 s on Super-G, 0.29 s on Downhill).
- Official intermediate times are on the same chart: one dot per timing point, placed where each athlete was at that time, and a bar with the time won or lost in each official section. The last value equals the official difference at the finish.
- A marker follows the left video; a click or drag in the chart moves both videos to that place. A grey "?" explains how to read it, and the guide has a step for it (eleven steps now).
- What the chart shows about the estimate: for Super-G bibs 3 and 6 the official gap at the second intermediate time is 0.86 s while the line says about 0.35 s there. The typical error holds on average (the benchmark: 0.28 s mean, 1.17 s worst), not for every pair and place; the chart and its help text say to trust the dot.
- Checks: `marks-check.mjs` has three more checks (38 in all): the chart shows the pair on screen with coloured stretches and a band; one dot and one section per official time, ending at the official finish gap; the marker shows the same value as the corner of the video, and a click at 60 % of the width puts the marker there. Passed against the local Worker with the real media on both pages, then, after deployment as version `d5506e29`, on both live pages.
- Not checked: Safari, phones, narrow windows.
- The report page was redeployed afterwards as version `95613fc2`, so that `/report.html` carries the paragraph about the chart; `smoke.py` passed.


## 2026-11-30, late night: report sections for Super-G and a third video

No change to the pages or the Worker; the report (`/report.html`) gained three parts, and the pipeline scripts changed.

- Report: Super-G gaps checked against the official intermediate times (0.28 s mean against the winner, 95 comparisons); how the Super-G starts were set without a clock; the third video (women's downhill, Zauchensee, a 30 fps web copy): 55 of 55 runs, 0.14 s alignment, start 8.3 s late. Known limits updated.
- Scripts: `auto_pipeline.py` has a `prune` stage (runs listed twice, replays by constant landmark delay); `index_video.py` resamples sources that are not 29.97 fps (checked: 600 frames of the Super-G video index to the same bytes as before); `clock_scan.py --every`; `export_web.py --no-clips`; `score/score_sg_splits.py` is new. Records: `analysis/pipeline/THIRD_VIDEO.md`.
- Deployed as version `bc72fdd2`; the new report sections are served; `smoke.py` passed; Worker tests 39 of 39. No browser check was run for this deployment, because the player page did not change.


## 2026-11-30, last round: a results page for the third race, and two report additions

- `/zauchensee.html` (new; `case_zauchensee.html`, built by `analysis/pipeline/export_case.py`): the third race as numbers. A table of the 55 runs with a link into the federation's video at each run, a gap chart for any two athletes with the official intermediate times, landmark buttons. On request the page embeds the federation's own YouTube video twice (privacy-enhanced host) and moves both players to the same place on the course. No video of that race is packaged or stored in R2.
- Report: a section "New to ski racing: what the split times mean" with a drawing, and a plain statement in the speed section that relative pace cannot answer a coach's question about carried speed.
- Player page: the gap chart keeps a margin on the right so that the last official dot does not sit under the labels. The race navigation has a third entry for the results page.
- README: "Generalisation test" and "Run it on a new race video".
- Checks: `marks-check.mjs` (38 checks) on both race pages against the local Worker with the real media: passed. Worker tests 39 of 39, `verify-package.mjs` passed. Deployed as version `a21b1a87`. On the live site: `smoke.py` passed; `marks-check.mjs` passed on the Downhill page; on `/zauchensee.html` the two embedded players loaded, played, jumped to a landmark and to a clicked place in the chart, and went back to the start, with no error on the page (a scripted run in headless Chrome, no screenshots). Not checked: that results page in Safari or on a phone, and whether the embedded player is available in every country.
