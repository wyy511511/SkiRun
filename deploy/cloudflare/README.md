# Cloudflare 最小可用演示

推荐先上线 **SG 双视频对齐复盘**：Workers Static Assets 放页面和研究报告；Worker 处理只读 API；R2 保存原有 MP4 和预生成缩略图。默认只发布 bib 6（冠军）与 bib 10（亚军）。所有准备都在本目录完成，不修改 `app/` 的本地编辑工作流。

这不是完整参赛版本：尚无 DH 界面、运动员速度 overlay、在线任意帧提取、云端可写标注或 GPU 三维重建。“播放速度”只是视频播放倍速。

## 当前文件

- `prepare.py`：生成只读前端，裁剪选手，修正缩略图来源，提取可见缩略图，输出上传清单。原始标志点来源保留在 `original_source`。
- `src/worker.mjs`：R2 流式 Range/HEAD/条件请求、GET 标注与时刻、预计算缩略图；所有写请求返回 405。
- `wrangler.jsonc`：ASSETS、MEDIA 两个绑定，无需提前把账户 ID 或密钥写进仓库。
- `upload.py`：默认只打印上传计划；`--local` 写本地模拟 R2；`--remote` 才上传云端，可加 `--jobs 4` 并行上传。
- `verify-package.mjs`、`test/worker.test.mjs`：离线集成检查和 Worker 测试。
- `test/browser/site-check.mjs`：用真实的无头 Chrome 检查播放、跳转、逐帧、联动和全部缩略图；本地预览和线上地址都能跑。
- `smoke.py`：部署后验证 API、HEAD、206、416；不会下载完整视频。
- `architecture-notes.md`：官方能力边界、费用、后续 D1/CPU/GPU 架构。
- `rollout-checklist.md`：分阶段产品验收；`api-audit.md`：具体接口契约。

## 先在本地验证

以下命令从仓库根目录执行。需要 Node 22、Python 3、FFmpeg；视频须仍在本地 `app/clips/`。

```sh
cd deploy/cloudflare
npm ci
python3 prepare.py --thumbnails
npm test
npm run verify
npm run dry-run
python3 upload.py
```

默认生成 `.generated/public`（约 135 KB）和 82 个媒体上传对象：2 个视频、80 张 JPEG，总计约 78.5 MB。视频不复制进静态资源目录。`.generated`、依赖、Wrangler 缓存和密钥文件均忽略提交。

如需真实本地浏览器预览，先导入模拟 R2，再启动 Wrangler：

```sh
python3 upload.py --local
npm run dev
# 另开一个终端，在本目录执行：
python3 smoke.py http://localhost:8787
```

离线接口测试通过不等于浏览器播放已验证。必须手动检查两画面首播、随机拖动、逐帧、同一时间/同一位置联动、每个标志点截图。CFR 帧号和浏览器 seek 精度仍沿用原实现，没有新增帧精确保证。

## 部署到自己的账号

先在 Cloudflare 确认目标账号及 R2 可用状态。以下步骤会上传素材并发布可访问的 Worker；使用专用演示 bucket，避免覆盖其他应用。若修改 bucket 名，必须同步修改 `wrangler.jsonc` 和 `upload.py --bucket` 参数。

```sh
npx wrangler login
npx wrangler whoami
npx wrangler r2 bucket create alpine-telemetry-demo-media
python3 upload.py --remote
npm run deploy
```

使用 deploy 输出的 `https://…workers.dev` 地址执行：

```sh
python3 smoke.py https://YOUR-WORKER.YOUR-SUBDOMAIN.workers.dev
```

线上演示（2026-11-23）发布了 5 位选手，用的是：

```sh
python3 prepare.py --bibs 6,10,9,28,19 --thumbnails
python3 upload.py --remote --jobs 4
npm run deploy
```

实际部署时遇到的情况：

- R2 要先在 Cloudflare 后台开通（Storage & databases → R2，需要绑定付款方式）。开通后接口要过几分钟才认，期间报 `code: 10042`。
- 账号还没有 workers.dev 子域名时，`wrangler deploy` 在非交互环境下会自动注册一个，这次是 `alpine-telemetry-cloudflare-demo`。可以在后台修改，修改后网址会变。
- 新子域名的 HTTPS 证书要等几分钟，期间访问会报 TLS 握手错误。
- Cloudflare 用 403（error 1010）拒绝 Python 默认的客户端名，所以 `smoke.py` 发送自己的 User-Agent。
- 浏览器检查：先启动 `"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless=new --remote-debugging-port=9333 --autoplay-policy=no-user-gesture-required about:blank`，再运行 `node test/browser/site-check.mjs https://YOUR-WORKER.YOUR-SUBDOMAIN.workers.dev /tmp/shots`。

API 与视频都是同源路径，R2 bucket 本身不需要开启 `r2.dev` 公共访问或配置跨域。`robots.txt` 仅用于避免索引，不是访问控制；需要仅自己/评委访问时，应先配置 Cloudflare Access 再分享地址。素材默认仍在 Git 忽略列表里，不能依赖 GitHub clone 自动包含视频。

GitHub 自动部署可作为下一步：首次仍需从本机上传忽略的 MP4/缩略图；CI 用构建器的无 `--thumbnails` 模式时也必须提供媒体或专门拆分静态构建。因此当前先用本机 Wrangler 发布，避免空 bucket 和缺素材的假成功。

## 为什么选择这个顺序

1. **只读演示**：先证明已有结果能可靠播放、跳转、同步。无需 D1、Queues、Containers 或 GPU 账单。
2. **保存标注**：加入登录、D1、修订版本与冲突处理；再开放按钮。不能仅把 405 删除便称可用。
3. **在线搜索同一时刻**：现有 FFmpeg/NumPy 索引迁到 CPU 执行器，返回任务 ID，前端显示排队/完成/失败。
4. **多模态/三维实验**：先选 15–30 秒、2–3 条 run 离线重建，输出质量与误差，再把结果放 R2 展示。需要自定义 CUDA 模型时接独立 GPU 执行器；Cloudflare 管网站、数据、任务与回调。

Workers 静态资源单文件限 25 MiB 且不支持原生 206 Range，本项目两个 MP4 都超限，因此视频走 R2。[官方限制](https://developers.cloudflare.com/workers/static-assets/billing-and-limitations/)

Workers AI 提供模型目录与特定模型的微调能力，不等于任意 PyTorch 模型托管。[模型与自定义需求](https://developers.cloudflare.com/workers-ai/platform/limits/)。Stream 可解决自适应播放，但转码后要复核时间和帧映射，当前先保留既有 MP4。

## 费用与退出

可以先检查免费计划是否足够；R2 Standard 的公开包含量为每月 10 GB-month，当前全部 31 个 clips 约 1.1 GiB，但配额按账户共享，开通状态也要检查。[R2 费用](https://developers.cloudflare.com/r2/pricing/)。不要为了试播直接开 Containers/GPU 或升级计划。

停止演示时可在 Cloudflare 停用该 Worker；媒体可以保留给下次发布。清理 bucket 是单独删除操作，本文不默认执行。后续换素材应采用版本化 key，避免浏览器缓存与标注时间映射不一致。

## 第二套数据：`/dh/`（2026-11-30）

`app/dh/data/publish.json` 存在时，`prepare.py` 会把滑降盲测的数据打包到 `/dh/`：页面和数据在静态资源的 `dh/` 目录，视频和缩略图在 R2 的 `dh/` 前缀下，Worker 按路径前缀读取对应的清单。只上传这一套用 `python3 upload.py --remote --jobs 6 --prefix dh/`。

## 验证状态

2026-11-23 已部署到 Cloudflare：<https://alpine-telemetry-demo.alpine-telemetry-cloudflare-demo.workers.dev>。发布了 bib 6、10、9、28、19 共 5 位选手（5 个视频、132 张缩略图，203.5 MB）。

Worker 测试 34 项、打包检查、`smoke.py` 和无头 Chrome 的 31 项检查，在本地预览和线上地址都通过。Safari 和手机浏览器还没有测。详细记录见 `validation.md`。
