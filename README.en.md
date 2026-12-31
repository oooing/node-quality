<p align="center"><a href="./README.md">简体中文</a> · <strong>English</strong> · <a href="./README.ja.md">日本語</a> · <a href="./README.ko.md">한국어</a> · <a href="./README.es.md">Español</a></p>

<h1 align="center">Yunjian · 云鉴</h1>

<p align="center"><strong>Compare Clash subscriptions over time and set a backup route for AI traffic.</strong></p>

<h2 align="center">Yunjian in 90 seconds</h2>

https://github.com/user-attachments/assets/f26f4e9b-cadb-43bc-b189-98653a0670f9

<p align="center">
  <sub>Play in 720p · Mandarin audio · English subtitles</sub><br />
  <a href="https://github.com/oooing/node-quality/releases/download/v0.9.1/Yunjian-90s-1080p.mp4">Download the 1080p original (Chinese)</a> · <a href="./docs/subtitles/Yunjian.en.srt">English subtitles (SRT)</a>
</p>

<p align="center">
  <a href="https://github.com/oooing/node-quality/releases/download/v0.9.10/Yunjian_0.9.10_x64-setup.exe"><img src="./docs/media/download.en.png" alt="Download for Windows x64" width="227" height="46" /></a>
</p>
<p align="center"><a href="https://github.com/oooing/node-quality/releases/tag/v0.9.10">V0.9.10 · Windows x64</a> · <a href="./docs/guide.zh-CN.md">User guide (Chinese)</a> · <a href="https://github.com/oooing/node-quality/issues">Report an issue</a></p>

## A 28 ms response. How does it hold up at night?

In the video, Xinghe’s Tokyo 03 responds in **28 ms** on a single check. Over seven days it averages **83 ms** and connects **87.4%** of the time. In the evening that rate falls to **50%**. Open a node card to compare a single result with its history.

<p align="center">
  <a href="./docs/media/routes.png"><img src="./docs/media/routes.png" alt="Six Xinghe nodes with IP purity, connection success rates, average latency and connection history" width="800" /></a>
</p>
<p align="center"><sub>Yunjian V0.9.1 with fictional subscriptions and sample IPs · Click an image to enlarge</sub></p>

<details>
<summary>See the seven-day history and the latest check for Tokyo 03</summary>

<p align="center">
  <a href="./docs/media/trend.png"><img src="./docs/media/trend.png" alt="Tokyo 03 has 167 samples, a 50% evening success rate and a 28 ms result on its latest check" width="436" /></a>
</p>

</details>

## Which subscription would you renew?

Switch from 节点 (Nodes) to 订阅 (Subscriptions) in the monitor. Compare the last **24 hours, 7, 30, 90, 180 or 365 days**. Across the 18 demo nodes, Haiwan offers the most reliable connections and Songlin has lower-risk exit IPs.

<p align="center">
  <a href="./docs/media/subscriptions.png"><img src="./docs/media/subscriptions.png" alt="Seven-day quality ranking with Haiwan at 98.2, Songlin at 94.8 and Xinghe at 82" width="780" /></a>
</p>
<p align="center"><sub>Haiwan leads on quality. Songlin leads on IP purity and overall score.</sub></p>

<details>
<summary>How quality, IP purity and the overall score work</summary>

| What matters to you? | What to compare | In the demo |
| --- | --- | --- |
| A reliable connection at night | Sort by quality. Check first-attempt success, latency variation and outages. | Haiwan leads with 98.2. |
| A low-risk exit IP | IP purity is 100 minus the IPPure risk score. Higher is better. | Songlin leads with 96.5. |
| A balance of both | Subscription score = (quality + 2 × IP purity) ÷ 3 × connectivity rate. | Songlin leads with 91.5. |

Each metric averages the nodes with a score. Zeros count and missing values are skipped. Open 怎么算 to check the counts and the math. Under the new formula, Songlin scores (94.8 + 2 × 96.5) ÷ 3 × 95.4% ≈ 91.5.

</details>

## Choose a backup from another subscription

Put Haiwan’s Tokyo 01 first and Songlin’s Osaka 02 second. When Tokyo goes offline, Clash sends new connections that match the AI rules through Osaka. It switches back when Tokyo recovers. With 仅 AI (AI only), regular browsing keeps its existing rules.

<p align="center">
  <a href="./docs/media/failover.png"><img src="./docs/media/failover.png" alt="Osaka 02 is active while Tokyo 01 remains first in the priority list" width="780" /></a>
</p>
<p align="center"><sub>The top line shows the active route. The list below keeps your preferred order.</sub></p>

<details>
<summary>Follow a switch from Tokyo to Osaka and back</summary>

<p align="center">
  <a href="./docs/media/switches.png"><img src="./docs/media/switches.png" alt="The primary check failed at 22:12:00 and recovered at 22:14:01. The route switched at 22:12:04 and switched back at 22:14:04." width="700" /></a>
</p>

On this PC, failures and recoveries use Clash check times. Switches use the time Yunjian observed them. Events while Yunjian is closed are not added later.

</details>

## Get started in three steps

1. **Check a subscription.** Pick one detected in Clash Verge Rev and click 检测 (Check). You can also import a URL or YAML file under 设置 → 线路. Checks use a separate Mihomo process and leave the active route in place.
2. **Monitor your nodes.** Choose subscriptions or nodes in 监控 → 监控设置 and start monitoring. Once you have a history, open 订阅 and click 查看节点 to inspect a provider’s nodes.
3. **Set the priority.** Right-click a node and choose 加入 AI 主备. Drag the nodes into order, choose 仅 AI and 本机 Clash, then click 保存并应用 (Save and apply).

Local failover requires Clash Verge Rev in rule mode, AI routing rules and a selector named `AI-固定节点`. You can also [configure a QNAP NAS](./docs/guide.zh-CN.md#nas-主备) or [export a Shadowrocket configuration](./docs/guide.zh-CN.md#ipad-和-iphone-小火箭).

## Install and update

Use Windows 10 or 11 x64 with your own subscription or node configuration. The desktop interface is in Chinese. Under 设置 → 更新 you can check for updates or let Yunjian download and verify them in the background. Updates install on exit. Minimizing to the tray keeps monitoring active.

Subscriptions, settings and history stay on your PC. Tests use some data and expose the tested node’s exit IP to the check services. Keep subscription links, QR codes and raw logs out of public issues.

---

<p align="center"><a href="https://github.com/oooing/node-quality/releases/download/v0.9.10/Yunjian_0.9.10_x64-setup.exe">Download for Windows x64</a> · <a href="https://github.com/oooing/node-quality/releases/tag/v0.9.10">Release notes</a> · <a href="./docs/guide.zh-CN.md#运行与构建">Build from source (Chinese)</a> · <a href="./LICENSE">License · GPL-3.0</a></p>
