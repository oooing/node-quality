<p align="center"><a href="./README.md">简体中文</a> · <strong>English</strong> · <a href="./README.ja.md">日本語</a> · <a href="./README.ko.md">한국어</a> · <a href="./README.es.md">Español</a></p>

<h1 align="center">Yunjian · 云鉴</h1>

<p align="center">Compare Clash subscriptions over time and set a backup route for AI traffic.</p>

<p align="center"><a href="https://github.com/oooing/node-quality/releases/download/v0.9.1/Yunjian_0.9.1_x64-setup.exe"><strong>Download for Windows x64 · V0.9.1</strong></a> · <a href="./docs/guide.zh-CN.md">User guide (Chinese)</a> · <a href="https://github.com/oooing/node-quality/releases/tag/v0.9.1">Release notes</a></p>

## Yunjian in 90 seconds

https://github.com/user-attachments/assets/f26f4e9b-cadb-43bc-b189-98653a0670f9

<p align="center"><sub>Mandarin audio · English subtitles</sub> · <a href="https://github.com/oooing/node-quality/releases/download/v0.9.1/Yunjian-90s-1080p.mp4">Download the 1080p original (Chinese)</a> · <a href="./docs/subtitles/Yunjian.en.srt">English subtitles (SRT)</a></p>

## Which subscription would you renew?

In the video, one Xinghe node responds in just 28 ms, then drops connections night after night. A week of measurements shows why the best choice for stability can differ from the best choice for a low-risk exit IP.

| What matters to you? | What to compare | In the demo |
| --- | --- | --- |
| A reliable connection at night | Sort by quality. Check first-attempt success, latency variation and outages. | Haiwan leads with 98.2. |
| A low-risk exit IP | IP purity is 100 minus the IPPure risk score. Higher is better. | Songlin leads with 96.5. |
| A balance of both | Subscription score = (quality + 2 × IP purity) ÷ 3. | Songlin leads with 95.9. |

The video uses fictional subscriptions and sample IP addresses. Compare nodes or subscriptions over **24 hours, 7 days or 30 days**. Open the score breakdown to see the calculation.

## From your first check to AI failover

1. **Check a subscription.** Choose one that Yunjian found in Clash Verge Rev and click 检测 (Check). You can also import a subscription URL or YAML file under 设置 → 线路. Tests run in a separate Mihomo process and leave your active route in place.
2. **Collect a history.** Choose what to track in 监控 → 监控设置 and start monitoring. Compare providers under 订阅 or open 节点 to see retries, outages and exit IP changes for a single node.
3. **Set up a backup.** Add nodes from different subscriptions to AI 主备. Drag the primary to the top and order the backups below it. Choose 仅 AI (AI only), then 保存并应用 (Save and apply). Regular browsing keeps its existing rules. 切换记录 shows local failover and recovery times.

Local failover requires Clash Verge Rev in rule mode, AI routing rules and a selector named `AI-固定节点`. Yunjian syncs the order. Clash checks the nodes, switches to the first available backup and returns to the primary when it recovers. You can also [configure a QNAP NAS](./docs/guide.zh-CN.md#nas-主备) or [export a Shadowrocket configuration](./docs/guide.zh-CN.md#ipad-和-iphone-小火箭).

## Install and update

Use Windows 10 or 11 x64 with your own subscription or node configuration. The desktop interface is in Chinese. Under 设置 → 更新 you can check for updates or let Yunjian download and verify them in the background. Updates install on exit. Minimizing to the tray keeps monitoring active.

Subscriptions, settings and history stay on your PC. Tests use some data and expose the tested node’s exit IP to the check services. Keep subscription links, QR codes and raw logs out of public issues.

---

[Report an issue](https://github.com/oooing/node-quality/issues) · [Build from source (Chinese)](./docs/guide.zh-CN.md#运行与构建) · [License · GPL-3.0](./LICENSE)
