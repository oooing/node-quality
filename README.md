<p align="center"><strong>简体中文</strong> · <a href="./README.en.md">English</a> · <a href="./README.ja.md">日本語</a> · <a href="./README.ko.md">한국어</a> · <a href="./README.es.md">Español</a></p>

<h1 align="center">云鉴 · Yunjian</h1>

<p align="center">比较 Clash 订阅的长期表现，为 AI 选好主线和备用线路。</p>

<p align="center"><a href="https://github.com/oooing/node-quality/releases/download/v0.9.1/Yunjian_0.9.1_x64-setup.exe"><strong>下载 Windows x64 版 · V0.9.1</strong></a> · <a href="./docs/guide.zh-CN.md">使用指南</a> · <a href="https://github.com/oooing/node-quality/releases/tag/v0.9.1">更新记录</a></p>

## 90 秒认识云鉴

https://github.com/user-attachments/assets/0e4eb10d-0dfc-4529-bd62-d123343f4b71

<p align="center"><sub>中文配音与字幕</sub> · <a href="https://github.com/oooing/node-quality/releases/download/v0.9.1/Yunjian-90s-1080p.mp4">下载 1080p 中文原片</a> · <a href="./docs/subtitles/Yunjian.zh-CN.srt">中文字幕 (SRT)</a></p>

## 哪个订阅值得续费？

视频里，星河的节点只要 28 ms，到了晚上却频繁掉线。把三个订阅放在一起看最近 7 天的表现，选主线和选低风险 IP 就有了不同的答案。

| 你关心什么 | 在云鉴里怎么看 | 片中示例 |
| --- | --- | --- |
| 晚上稳不稳 | 按质量排序，查看一次连通率、延迟波动和断线记录 | 海湾质量最高，98.2 分 |
| 出口 IP 风险低不低 | 纯净度 = 100 − IPPure 风险分，越高越好 | 松林纯净度最高，96.5 分 |
| 两项都想兼顾 | 订阅综合分 =（质量 + 纯净度 × 2）÷ 3 | 松林综合分最高，95.9 分 |

片中订阅和 IP 均为演示数据。云鉴可按 **24 小时、7 天、30 天** 对比节点和订阅，点开「怎么算」即可核对分数。

## 从第一次检测到 AI 主备

1. **检测线路**　打开云鉴，选择 Clash Verge Rev 中的订阅，点「检测」。也可以从「设置 → 线路」添加订阅链接或导入 YAML。检测使用独立的 Mihomo 进程，保持当前线路不变。
2. **积累记录**　在「监控 → 监控设置」选定范围后开启监控。切到「订阅」比较各家表现，切回「节点」查看某条线路何时重试、断线或更换出口 IP。
3. **设置 AI 主备**　从不同订阅添加节点，拖动排序，第一条作为主线。选「仅 AI」并「保存并应用」后，匹配 AI 规则的流量按主备顺序切换，普通网页沿用原来的分流规则。可在「切换记录」查看本机的故障和恢复时间。

本机主备需要 Clash Verge Rev 规则模式、AI 分流规则和「AI-固定节点」代理组。云鉴保存并同步顺序，Clash 负责检测、切换和回切。另支持[在 QNAP NAS 上配置主备](./docs/guide.zh-CN.md#nas-主备)和[为小火箭生成配置](./docs/guide.zh-CN.md#ipad-和-iphone-小火箭)。

## 安装与更新

使用 Windows 10 或 11 x64。请自备订阅或节点配置。安装后可在「设置 → 更新」手动检查，或让云鉴在后台下载并校验新版本。完全退出时自动安装，收进托盘会继续监控。

订阅、设置和检测历史保存在本机。检测服务能看到被测节点的出口 IP，检测会消耗少量流量。请勿在公开反馈中粘贴订阅链接、二维码或原始日志。

---

[反馈问题](https://github.com/oooing/node-quality/issues) · [从源码构建](./docs/guide.zh-CN.md#运行与构建) · [开源许可 · GPL-3.0](./LICENSE)
