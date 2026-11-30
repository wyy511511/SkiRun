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
