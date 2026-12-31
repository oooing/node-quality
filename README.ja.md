<p align="center"><a href="./README.md">简体中文</a> · <a href="./README.en.md">English</a> · <strong>日本語</strong> · <a href="./README.ko.md">한국어</a> · <a href="./README.es.md">Español</a></p>

<h1 align="center">Yunjian · 云鉴</h1>

<p align="center"><strong>Clash のサブスクリプションを長期的に比較し、AI 通信用の主回線と予備回線を選べます。</strong></p>

<h2 align="center">90 秒でわかる Yunjian</h2>

https://github.com/user-attachments/assets/119f4343-b26b-4877-922a-2cfc3d89e198

<p align="center">
  <sub>720p で再生 · 中国語音声・日本語字幕</sub><br />
  <a href="https://github.com/oooing/node-quality/releases/download/v0.9.1/Yunjian-90s-1080p.mp4">1080p オリジナル版（中国語）</a> · <a href="./docs/subtitles/Yunjian.ja.srt">日本語字幕 (SRT)</a>
</p>

<p align="center">
  <a href="https://github.com/oooing/node-quality/releases/download/v0.9.10/Yunjian_0.9.10_x64-setup.exe"><img src="./docs/media/download.ja.png" alt="Windows x64 版をダウンロード" width="253" height="46" /></a>
</p>
<p align="center"><a href="https://github.com/oooing/node-quality/releases/tag/v0.9.10">V0.9.10 · Windows x64</a> · <a href="./docs/guide.zh-CN.md">利用ガイド（中国語）</a> · <a href="https://github.com/oooing/node-quality/issues">問題を報告</a></p>

## 遅延 28 ms の回線は夜も安定している？

動画の「星河」の東京 03 は、単発の測定では **28 ms**。7 日間の平均遅延は **83 ms**、接続成功率は **87.4%** で、夜間に限ると **50%** でした。回線カードを開くと、直近の結果と過去の傾向を見比べられます。

<p align="center">
  <a href="./docs/media/routes.png"><img src="./docs/media/routes.png" alt="星河の 6 つの回線カードに IP 純度、接続成功率、平均遅延、接続履歴を表示" width="800" /></a>
</p>
<p align="center"><sub>Yunjian V0.9.1 の画面。契約と IP アドレスはサンプルです · 画像をクリックして拡大</sub></p>

<details>
<summary>東京 03 の 7 日間の推移と直近の測定結果を見る</summary>

<p align="center">
  <a href="./docs/media/trend.png"><img src="./docs/media/trend.png" alt="東京 03 は 167 回の測定で夜間の接続成功率が 50%。直近の遅延は 28 ms" width="436" /></a>
</p>

</details>

## どのサブスクリプションを更新する？

「监控」で「节点」（ノード）から「订阅」（契約）に切り替え、**24 時間・7 日間・30 日間・90 日間・180 日間・365 日間**のいずれかを選びます。動画の 18 ノードで比べると、「海湾」は接続が最も安定し、「松林」は出口 IP のリスクが低くなっています。

<p align="center">
  <a href="./docs/media/subscriptions.png"><img src="./docs/media/subscriptions.png" alt="直近 7 日間の品質は海湾 98.2 点、松林 94.8 点、星河 82 点" width="780" /></a>
</p>
<p align="center"><sub>品質では「海湾」が首位。IP 純度と総合点では「松林」が首位です。</sub></p>

<details>
<summary>品質、IP 純度、総合点の算出方法を見る</summary>

| 重視すること | 比較方法 | 動画の例 |
| --- | --- | --- |
| 夜間の安定性 | 品質順に並べ、初回接続の成功率、遅延のばらつき、切断履歴を確認 | 「海湾」が 98.2 点で首位 |
| 出口 IP のリスク | IP 純度は 100 から IPPure のリスクスコアを引いた値。高いほど低リスク | 「松林」が 96.5 点で首位 |
| 両者のバランス | 契約ごとの総合点 =（品質 + IP 純度 × 2）÷ 3 × 接続成功率 | 「松林」が 91.5 点で首位 |

品質と IP 純度はそれぞれ点数のあるノードの平均です。0 点は含め、未採点は除きます。「怎么算」で対象数と計算式を確認できます。新しい計算式での「松林」の総合点は（94.8 + 96.5 × 2）÷ 3 × 95.4% ≈ 91.5 点です。

</details>

## 別の契約から予備回線を選ぶ

「海湾」の東京 01 を先頭に、「松林」の大阪 02 を 2 番目に設定します。東京で障害が起きると、Clash は AI ルールに一致する新しい接続を大阪に切り替え、復旧後に東京に戻します。「仅 AI」なら通常のウェブ閲覧には従来のルールが適用されます。

<p align="center">
  <a href="./docs/media/failover.png"><img src="./docs/media/failover.png" alt="優先順位は東京 01、大阪 02 のままで、現在の接続先は大阪 02" width="780" /></a>
</p>
<p align="center"><sub>上部に使用中の回線、下の一覧に設定した優先順位が表示されます。</sub></p>

<details>
<summary>東京から大阪に切り替わり、東京に戻るまでの履歴を見る</summary>

<p align="center">
  <a href="./docs/media/switches.png"><img src="./docs/media/switches.png" alt="22:12:00 に主回線の確認に失敗し、22:12:04 に予備回線に切り替え。22:14:01 に復旧、22:14:04 に主回線に復帰" width="700" /></a>
</p>

PC の障害と復旧には Clash が検知した時刻、切り替えには Yunjian が確認した時刻を記録します。Yunjian の終了中に起きた切り替えは記録されません。

</details>

## 使い始めるまでの 3 ステップ

1. **測定する。** Clash Verge Rev から読み込んだ契約を選び、「检测」を押します。「设置 → 线路」から URL や YAML ファイルも取り込めます。測定には独立した Mihomo プロセスを使うため、使用中の回線は変わりません。
2. **監視を始める。** 「监控 → 监控设置」で対象の契約やノードを選びます。記録がたまったら「订阅」で順位を比較し、「查看节点」で個々の回線を確認します。
3. **優先順位を決める。** ノードを右クリックして「加入 AI 主备」を選び、ドラッグして並べ替えます。「仅 AI」と「本机 Clash」を選択し、「保存并应用」を押します。

PC では Clash Verge Rev のルールモード、AI 用の振り分けルール、`AI-固定节点` という選択グループが必要です。[QNAP NAS への設定](./docs/guide.zh-CN.md#nas-主备)と [Shadowrocket 用設定の出力](./docs/guide.zh-CN.md#ipad-和-iphone-小火箭)にも対応しています。

## インストールと更新

Windows 10 / 11 x64 に対応しています。ご自身の契約またはノード設定をご用意ください。アプリの表示言語は中国語です。「设置 → 更新」から手動で確認するか、バックグラウンドで自動ダウンロードと検証を行えます。更新はアプリの終了時に適用され、タスクトレイに格納した場合は監視が続きます。

契約情報・設定・履歴は PC 内に保存されます。測定には通信量がかかり、測定先のサービスには対象ノードの出口 IP が伝わります。公開 Issue に契約 URL、QR コード、生のログを掲載しないでください。

---

<p align="center"><a href="https://github.com/oooing/node-quality/releases/download/v0.9.10/Yunjian_0.9.10_x64-setup.exe">Windows x64 版をダウンロード</a> · <a href="https://github.com/oooing/node-quality/releases/tag/v0.9.10">リリースノート</a> · <a href="./docs/guide.zh-CN.md#运行与构建">ソースからビルド（中国語）</a> · <a href="./LICENSE">ライセンス · GPL-3.0</a></p>
