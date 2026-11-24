# Alpine telemetry 的 Cloudflare 架构研究

核验日期：2026-11-17。此文件是设计与官方资料核验，不代表资源已创建、应用已发布或账户已具备付费权限。

## 推荐主线

保留现有原生双播放器。Workers Static Assets 承载 HTML/JS；Worker API + D1 保存教练校正和片段标注；R2 保存 1.1 GB 的现有 run clips、缩略图和版本化分析结果。先把已验证的结果可靠地搬上云，再逐步把 CPU 分析和 GPU 几何实验变为异步任务。不要在第一次部署中同时迁移全部分析脚本。

精细几何模型与产品部署是两个可独立推进的工作包。Cloudflare 的托管推理能力不等于任意 PyTorch/CUDA 模型可以直接上传。

## 当前 Python 服务的迁移边界

已读 `app/serve.py`、`app/index.html`、`requirements.txt` 和 `analysis/prototypes/sg_landmarks.py`。现有应用并非只有静态 HTML：

| 当前能力 | 云上第一版 | 完整服务化后 |
| --- | --- | --- |
| 双视频、拖动、步进、已有 landmarks | 保留浏览器逻辑，视频切换为 R2 地址 | 不必换播放器 |
| GET/POST annotations | Worker + D1；保留现有数据格式便于迁移 | 加修订版本和作者 |
| GET/POST moments | D1 保存，已有 hits 可直接展示 | 新建任务异步计算 hits |
| `/api/frame` 动态 FFmpeg 截图 | 预提取常用证据缩略图；任意帧可由浏览器本地抓取并明确时间 | CPU Container 截图并缓存到 R2 |
| `locate_moment` 的 NumPy/OpenCV 检索 | 预计算结果，或明确显示计算尚不可用 | Container 载入分片/缓存索引后执行 |
| 本地 JSON、锁、磁盘缓存 | D1 事务及 R2 对象 | 不能依赖某个实例的临时磁盘 |

本地实测目录体积：clips 约 1.1 GB；sg_index 约 582 MB；thumbs 约 2.9 MB。普通 Workers 128 MB 内存不足以按现有方式载入整个索引。`ThreadingHTTPServer`、`subprocess` FFmpeg、CPython 原生 OpenCV wheel、可写持久化目录也不能原样迁移为普通 Worker。Python Workers 支持纯 Python、PyEmscripten 与 Pyodide 包，不能把它当普通 Linux Python 主机。[Python packages](https://developers.cloudflare.com/workers/languages/python/packages/)、[Workers limits](https://developers.cloudflare.com/workers/platform/limits/)

若容器化现有服务，需要监听容器可达接口而非只监听 `127.0.0.1`，将 JSON 写入改为持久服务，控制 FFmpeg 并发，避免公开端点无限触发重计算。Containers 默认磁盘临时；休眠后恢复为镜像中的初始磁盘。官方虽提供快照和 R2 FUSE 选项，D1/R2 仍更适合本应用的权威持久数据。[Containers FAQ](https://developers.cloudflare.com/containers/faq/)

## 视频与帧同步

Workers 静态资源当前不原生返回 Range 的 `206` 响应；单个静态文件上限 25 MiB。因此不要把现有 clips 全放进 Static Assets。使用 R2 ranged reads，Worker 路由应正确返回 `206`、`Content-Range`、`Content-Length`、`Accept-Ranges`，处理 HEAD 和无效 Range；流式传输，不缓存整段视频进内存。[Static Assets limitations](https://developers.cloudflare.com/workers/static-assets/billing-and-limitations/)、[R2 API](https://developers.cloudflare.com/r2/api/workers/workers-api-reference/)

Stream 的收益是托管转码与 HLS/DASH 自适应播放；它允许使用自有播放器。因此“采用 Stream”不等于“必须嵌入 iframe”。但本项目重点是核对帧、校正时间和双画面比较，R2 + 已知编码 MP4 的迁移变量更少。Stream 重新编码；官方当前说明最高 90 FPS，可变帧率会丢弃额外帧。若切换，必须在同一源素材上核验 PTS 对应，不沿用未经核验的帧编号。[Stream own player](https://developers.cloudflare.com/stream/viewing-videos/using-own-player/)、[Stream uploads](https://developers.cloudflare.com/stream/uploading-videos/)

当前播放器用 `currentTime * (60000/1001)` 推算帧，隐含 CFR 假设。长期应让源 PTS、clip PTS、比赛 elapsed time 成为独立字段，并记录映射。`requestVideoFrameCallback` 的 `mediaTime` 更适合确认浏览器实际显示帧；它是显示同步接口，不是保证任意编码都能帧精确 seek 的承诺。[MDN video frame callback](https://developer.mozilla.org/en-US/docs/Web/API/HTMLVideoElement/requestVideoFrameCallback)

跨域读帧必须正确配置 CORS；仅能播放并不证明 canvas 能读取。R2 的 `r2.dev` 是限流的开发地址，正式演示使用自定义域或 Worker 路由。[R2 CORS](https://developers.cloudflare.com/r2/buckets/cors/)、[R2 public buckets](https://developers.cloudflare.com/r2/buckets/public-buckets/)

## GPU 与几何模型

Workers AI 是 Cloudflare GPU 上的模型目录服务，适合先实测目录里已有 OCR/视觉模型，或者使用支持的基础模型与 LoRA。官方对私有自定义模型指向定制需求联系表；没有证据支持“任意 VGGT、MASt3R、Depth Anything、PyTorch checkpoint 都能自助部署”。LoRA 上传也不是上传任意模型架构。[Workers AI overview](https://developers.cloudflare.com/workers-ai/)、[AI limits and custom requirements](https://developers.cloudflare.com/workers-ai/platform/limits/)、[fine tunes](https://developers.cloudflare.com/workers-ai/features/fine-tunes/)

Containers 已提供 Linux 容器与 CPU/RAM/disk 规格，适合 FFmpeg、OpenCV、NumPy 和 CPU 检索。当前官方自助规格没有 GPU/CUDA 选项；这只能支持“本方案不能依赖 Containers 提供 GPU”的结论，不能推断 Cloudflare 永远没有定制 GPU 产品。现有最大标准实例为 4 vCPU、12 GiB RAM、20 GB disk；也有自定义 CPU/内存/磁盘规格。[Container instance types](https://developers.cloudflare.com/containers/platform/limits/)

任意几何模型可先在本机或已授权 GPU 环境做离线实验，结果上传 R2。若验证有效，再接独立 GPU 执行器的异步 HTTP API。Cloudflare 保留应用、任务管理、数据与回调校验；GPU 执行位置及费用应如实说明。未核验模型速度和显存前，不预估每次分析耗时或费用。

## 异步任务分级

1. 第一版没有队列：发布既有分析；标注改动写 D1；播放立即工作。
2. 第二版增加一个 CPU 分析任务：POST 创建 `job_id`，返回 202；任务读取 R2 索引、执行检索、写 R2 结果与 D1 状态；前端轮询。
3. 多阶段或 GPU 版本用 Workflows 管理 `submitted → processing → awaiting-review → complete/failed`，支持等待 GPU 回调和人工复核。Queue 只在需要削峰、批量分发、并发控制时加，不必与 Workflows 同时起步。

Queues 默认至少一次投递，故每项任务必须有可重复使用的幂等键，例如 `asset_hash + algorithm_version + parameters_hash`。消息里只放任务 ID 和 R2 key，不放视频、模型或大数组；消息上限 128 KB。[Queues guarantees](https://developers.cloudflare.com/queues/reference/delivery-guarantees/)、[Queues limits](https://developers.cloudflare.com/queues/platform/limits/)

Workflows 可以 `waitForEvent` 等待事件；外部 GPU 回调应经 Worker 验签，再更新 D1/发送事件。工作流负责协调，不会解除普通 Worker 的内存与原生二进制运行限制。[Workflow events](https://developers.cloudflare.com/workflows/build/events-and-parameters/)

## 轻量 demo 费用参考

以下为核验日官方公开价目，不代表用户账户已经开通产品，亦不承诺整套服务免费。用量配额常按账户共享。

| 服务 | 公开价目及包含量 | 对本项目的含义 |
| --- | --- | --- |
| Workers | Free 每日 100k 动态请求；Paid 基础 $5/月，包含每月 10m 请求与 30m CPU ms；静态请求不调用 Worker 时免费不限量 | 小规模 UI/API 可先按 Free 验证；不要为了部署盲目升级 |
| R2 Standard | 每月包含 10 GB-month、1m Class A、10m Class B；超出存储 $0.015/GB-month；直接 egress 免费 | 1.1 GB clips 和少量结果低于存储包含量，但仍须检查账户已有用量与开通状态 |
| D1 | Free 5m rows read/日、100k rows write/日、总 5 GB | 少量标注与任务记录通常用量很低；索引避免全表扫描 |
| Stream | 存储容量按 $5/月/1000 分钟档购买；播放 $1/1000 分钟，编码与上传不另收费 | 不是按 60 分钟比例只收 $0.30；100 人各播放双画面 10 分钟约 2000 播放分钟，播放约 $2，另加存储档 |
| Workers AI | 10k neurons/日包含；Paid 超出 $0.011/1000 neurons，某些模型需付费方式 | 必须按实际模型与图像用量估算；不能换算成统一每帧价格 |
| Containers | 需要 Workers Paid；包含 25 GiB-hour 内存、375 vCPU-minute、200 GB-hour 磁盘；额外按资源秒收费 | 按需启动，持续占用 RAM/disk 也收费；另涉及 Worker/DO 计费 |
| Queues | Free 10k operations/日；Paid 每月 1m 包含后 $0.40/million | 常规一次消息投递约 write/read/delete 三次操作，重试增加操作 |
| Workflows | Free 3000 steps/日；Paid 500k steps/月后 $0.80/100k；还有共享 Workers 与状态存储计费 | 少量 demo 任务很轻；不宜对每一视频帧建立步骤 |

价目来源：[Workers](https://developers.cloudflare.com/workers/platform/pricing/)、[R2](https://developers.cloudflare.com/r2/pricing/)、[D1](https://developers.cloudflare.com/d1/platform/pricing/)、[Stream](https://developers.cloudflare.com/stream/pricing/)、[Workers AI](https://developers.cloudflare.com/workers-ai/platform/pricing/)、[Containers](https://developers.cloudflare.com/containers/platform/pricing/)、[Queues](https://developers.cloudflare.com/queues/platform/pricing/)、[Workflows](https://developers.cloudflare.com/workflows/reference/pricing/)。

## 最小发布验收

- 首页、已有证据、两个视频都从部署地址可访问；随机拖动返回有效 Range；Safari/Chrome 各验证一次。
- 标注刷新仍在；写入接口受限制，公共观众不能覆盖作者标注。
- 动态检索未部署时清楚说明其状态，不能保存了 moment 就假装已完成所有选手匹配。
- 速度未知或只具相对位置时保持空值及来源，不把几何研究结果伪装成已验证绝对速度。
- 部署状态分别记录：本地构建通过、云资源已绑定、上传完成、在线播放通过；只有最后两项验证后才称可用。
