<p align="center"><a href="./README.md">简体中文</a> · <a href="./README.en.md">English</a> · <strong>日本語</strong> · <a href="./README.ko.md">한국어</a> · <a href="./README.es.md">Español</a></p>

<h1 align="center">Yunjian · 云鉴</h1>

<p align="center">Clash のサブスクリプションを長期的に比較し、AI 通信用の主回線と予備回線を選べます。</p>

<p align="center"><a href="https://github.com/oooing/node-quality/releases/download/v0.9.1/Yunjian_0.9.1_x64-setup.exe"><strong>Windows x64 版をダウンロード · V0.9.1</strong></a> · <a href="./docs/guide.zh-CN.md">利用ガイド（中国語）</a> · <a href="https://github.com/oooing/node-quality/releases/tag/v0.9.1">リリースノート</a></p>

## 90 秒でわかる Yunjian

https://github.com/user-attachments/assets/119f4343-b26b-4877-922a-2cfc3d89e198

<p align="center"><sub>中国語音声・日本語字幕</sub> · <a href="https://github.com/oooing/node-quality/releases/download/v0.9.1/Yunjian-90s-1080p.mp4">1080p オリジナル版（中国語）</a> · <a href="./docs/subtitles/Yunjian.ja.srt">日本語字幕 (SRT)</a></p>

## どのサブスクリプションを更新する？

動画に登場する「星河」のノードは遅延がわずか 28 ms。それでも夜になると、たびたび接続が切れます。直近 7 日間の記録を比較すると、安定性を重視する場合と、出口 IP のリスクを抑えたい場合で選ぶ回線が変わります。

| 重視すること | 比較方法 | 動画の例 |
| --- | --- | --- |
| 夜間の安定性 | 品質順に並べ、初回接続の成功率、遅延のばらつき、切断履歴を確認 | 「海湾」が 98.2 点で首位 |
| 出口 IP のリスク | IP 純度は 100 から IPPure のリスクスコアを引いた値。高いほど低リスク | 「松林」が 96.5 点で首位 |
| 両者のバランス | 契約ごとの総合点 =（品質 + IP 純度 × 2）÷ 3 | 「松林」が 95.9 点で首位 |

動画の契約名と IP アドレスは説明用のサンプルです。**24 時間・7 日間・30 日間**のいずれかを選んで、ノード別または契約別に比較できます。「怎么算」を開くと計算の内訳を確認できます。

## 測定から AI 回線の自動切り替えまで

1. **回線を測定する。** Clash Verge Rev から読み込まれた契約を選び、「检测」を押します。「设置 → 线路」から URL や YAML ファイルも取り込めます。測定には独立した Mihomo プロセスを使うため、使用中の回線は変わりません。
2. **履歴を残す。** 「监控 → 监控设置」で対象を選び、監視を開始します。「订阅」で契約を比較し、「节点」で個々の再試行・切断・出口 IP の変化を確認できます。
3. **予備回線を設定する。** 「AI 主备」に複数の契約からノードを追加し、主回線を一番上にドラッグします。「仅 AI」を選んで「保存并应用」を押すと、通常のウェブ閲覧は従来のルールのまま、AI 通信に予備回線が適用されます。「切换记录」で切り替えと復旧の時刻を確認できます。

PC では Clash Verge Rev のルールモード、AI 用の振り分けルール、`AI-固定节点` という選択グループが必要です。Yunjian が優先順を同期し、Clash が接続確認、予備回線への切り替え、復旧時の切り戻しを行います。[QNAP NAS への設定](./docs/guide.zh-CN.md#nas-主备)と [Shadowrocket 用設定の出力](./docs/guide.zh-CN.md#ipad-和-iphone-小火箭)にも対応しています。

## インストールと更新

Windows 10 / 11 x64 に対応しています。ご自身の契約またはノード設定をご用意ください。アプリの表示言語は中国語です。「设置 → 更新」から手動で確認するか、バックグラウンドで自動ダウンロードと検証を行えます。更新はアプリの終了時に適用され、タスクトレイに格納した場合は監視が続きます。

契約情報・設定・履歴は PC 内に保存されます。測定には通信量がかかり、測定先のサービスには対象ノードの出口 IP が伝わります。公開 Issue に契約 URL、QR コード、生のログを掲載しないでください。

---

[問題を報告](https://github.com/oooing/node-quality/issues) · [ソースからビルド（中国語）](./docs/guide.zh-CN.md#运行与构建) · [ライセンス · GPL-3.0](./LICENSE)
