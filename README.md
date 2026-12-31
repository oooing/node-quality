<p align="center"><strong>简体中文</strong> · <a href="./README.en.md">English</a> · <a href="./README.ja.md">日本語</a> · <a href="./README.ko.md">한국어</a> · <a href="./README.es.md">Español</a></p>

<h1 align="center">云鉴 · Yunjian</h1>

<p align="center"><strong>比较 Clash 订阅的长期表现，为 AI 选好主线和备用线路。</strong></p>

<h2 align="center">90 秒认识云鉴</h2>

https://github.com/user-attachments/assets/0e4eb10d-0dfc-4529-bd62-d123343f4b71

<p align="center">
  <sub>720p 在线播放 · 中文配音与字幕</sub><br />
  <a href="https://github.com/oooing/node-quality/releases/download/v0.9.1/Yunjian-90s-1080p.mp4">下载 1080p 中文原片</a> · <a href="./docs/subtitles/Yunjian.zh-CN.srt">中文字幕 (SRT)</a>
</p>

<p align="center">
  <a href="https://github.com/oooing/node-quality/releases/download/v0.9.10/Yunjian_0.9.10_x64-setup.exe"><img src="./docs/media/download.zh-CN.png" alt="下载 Windows x64 版" width="208" height="46" /></a>
</p>
<p align="center"><a href="https://github.com/oooing/node-quality/releases/tag/v0.9.10">V0.9.10 · Windows x64</a> · <a href="./docs/guide.zh-CN.md">使用指南</a> · <a href="https://github.com/oooing/node-quality/issues">反馈问题</a></p>

## 28 ms 的线路，晚上还稳吗？

视频里，星河的「东京 03」单次延迟只有 **28 ms**。看近 7 天的记录，平均延迟是 **83 ms**，连通率为 **87.4%**，夜间连通率只有 **50%**。点开线路卡片，就能对照单次检测和长期记录。

<p align="center">
  <a href="./docs/media/routes.png"><img src="./docs/media/routes.png" alt="星河的六条线路，卡片上显示纯净度、连通率、平均延迟和近期连通记录" width="800" /></a>
</p>
<p align="center"><sub>云鉴 V0.9.1 实际界面 · 订阅和 IP 均为演示数据 · 点击图片查看大图</sub></p>

<details>
<summary>展开「东京 03」的 7 天连通走势和单次检测结果</summary>

<p align="center">
  <a href="./docs/media/trend.png"><img src="./docs/media/trend.png" alt="东京 03 的 167 次采样及夜间连通率，底部是最近一次 28 ms 的检测记录" width="436" /></a>
</p>

</details>

## 哪个订阅值得续费？

在「监控」里从「节点」切到「订阅」，就能比较近 **24 小时、7 天、30 天、90 天、180 天或 365 天** 的表现。下图的 18 个节点里，海湾整体最稳，松林的出口 IP 风险更低。

<p align="center">
  <a href="./docs/media/subscriptions.png"><img src="./docs/media/subscriptions.png" alt="三个订阅按近 7 天质量分排名，海湾 98.2 分，松林 94.8 分，星河 82 分" width="780" /></a>
</p>
<p align="center"><sub>按质量排序，海湾第一。切到纯净度或综合排名，松林第一。</sub></p>

<details>
<summary>展开查看质量、纯净度和综合分的计算依据</summary>

| 你关心什么 | 在云鉴里怎么看 | 片中示例 |
| --- | --- | --- |
| 晚上稳不稳 | 按质量排序，查看一次连通率、延迟波动和断线记录 | 海湾质量最高，98.2 分 |
| 出口 IP 风险低不低 | 纯净度 = 100 − IPPure 风险分，越高越好 | 松林纯净度最高，96.5 分 |
| 两项都想兼顾 | 订阅综合分 =（质量 + 纯净度 × 2）÷ 3 × 连通率 | 松林综合分最高，91.5 分 |

订阅质量和纯净度分别取有分节点的平均值，0 分计入，缺分跳过。点「怎么算」可以核对参评数量和公式。按新版公式，松林的综合分为（94.8 + 96.5 × 2）÷ 3 × 95.4% ≈ 91.5。

</details>

## 主线和备用可以来自不同订阅

把海湾的「东京 01」放在第一位，松林的「大阪 02」放在第二位。主线断开后，Clash 把符合 AI 规则的新连接切到大阪，东京恢复后再切回来。选「仅 AI」时，普通网页沿用原来的分流规则。

<p align="center">
  <a href="./docs/media/failover.png"><img src="./docs/media/failover.png" alt="AI 主备的顺序仍是东京 01 在前、大阪 02 在后，顶部显示当前使用大阪 02" width="780" /></a>
</p>
<p align="center"><sub>顶部「已接管」旁边显示当前线路，下方列表保留原来的主备顺序。</sub></p>

<details>
<summary>展开一次完整的切换记录，从东京切到大阪，再回到东京</summary>

<p align="center">
  <a href="./docs/media/switches.png"><img src="./docs/media/switches.png" alt="22:12:00 主线检测失败，22:12:04 观察到切至备用，22:14:01 主线恢复，22:14:04 观察到回切" width="700" /></a>
</p>

本机按 Clash 的检测时间记录失败与恢复，按云鉴观察到的时间记录切换。退出云鉴期间的切换不会补记。

</details>

## 三步开始使用

1. **检测**　选择云鉴从 Clash Verge Rev 读取的订阅，点「检测」。也可以在「设置 → 线路」导入订阅链接或 YAML。检测使用独立的 Mihomo 进程，保持现用线路不变。
2. **监控**　在「监控 → 监控设置」选择订阅或节点，开启监控。积累记录后，切到「订阅」看排名，点「查看节点」找出具体线路。
3. **配置主备**　右键线路，选「加入 AI 主备」。拖动调整顺序，选「仅 AI」和「本机 Clash」，点「保存并应用」。

本机需要 Clash Verge Rev 规则模式、AI 分流规则和 `AI-固定节点` 代理组。另支持[配置 QNAP NAS](./docs/guide.zh-CN.md#nas-主备) 和[导出小火箭配置](./docs/guide.zh-CN.md#ipad-和-iphone-小火箭)。

## 安装与更新

使用 Windows 10 或 11 x64。请自备订阅或节点配置。安装后可在「设置 → 更新」手动检查，或让云鉴在后台下载并校验新版本。完全退出时自动安装，收进托盘会继续监控。

订阅、设置和检测历史保存在本机。检测服务能看到被测节点的出口 IP，检测会消耗少量流量。请勿在公开反馈中粘贴订阅链接、二维码或原始日志。

---

<p align="center"><a href="https://github.com/oooing/node-quality/releases/download/v0.9.10/Yunjian_0.9.10_x64-setup.exe">下载 Windows x64 版</a> · <a href="https://github.com/oooing/node-quality/releases/tag/v0.9.10">更新记录</a> · <a href="./docs/guide.zh-CN.md#运行与构建">从源码构建</a> · <a href="./LICENSE">开源许可 · GPL-3.0</a></p>
