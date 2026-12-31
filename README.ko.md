<p align="center"><a href="./README.md">简体中文</a> · <a href="./README.en.md">English</a> · <a href="./README.ja.md">日本語</a> · <strong>한국어</strong> · <a href="./README.es.md">Español</a></p>

<h1 align="center">Yunjian · 云鉴</h1>

<p align="center"><strong>Clash 구독별 품질을 비교하고 AI 트래픽에 사용할 주 회선과 예비 회선을 정하세요.</strong></p>

<h2 align="center">90초로 보는 Yunjian</h2>

https://github.com/user-attachments/assets/df652c78-94be-4622-be0d-5368b4b21786

<p align="center">
  <sub>720p 재생 · 중국어 음성 · 한국어 자막</sub><br />
  <a href="https://github.com/oooing/node-quality/releases/download/v0.9.1/Yunjian-90s-1080p.mp4">1080p 원본 다운로드(중국어)</a> · <a href="./docs/subtitles/Yunjian.ko.srt">한국어 자막 (SRT)</a>
</p>

<p align="center">
  <a href="https://github.com/oooing/node-quality/releases/download/v0.9.10/Yunjian_0.9.10_x64-setup.exe"><img src="./docs/media/download.ko.png" alt="Windows x64 다운로드" width="208" height="46" /></a>
</p>
<p align="center"><a href="https://github.com/oooing/node-quality/releases/tag/v0.9.10">V0.9.10 · Windows x64</a> · <a href="./docs/guide.zh-CN.md">사용 가이드(중국어)</a> · <a href="https://github.com/oooing/node-quality/issues">문제 신고</a></p>

## 지연 시간이 28ms인 회선, 밤에도 안정적일까요?

영상 속 싱허의 도쿄 03은 한 번 측정했을 때 지연 시간이 **28ms**였습니다. 하지만 7일간 평균 지연 시간은 **83ms**, 연결 성공률은 **87.4%**였고 야간 성공률은 **50%**에 그쳤습니다. 회선 카드를 열면 최근 측정값과 장기 기록을 비교할 수 있습니다.

<p align="center">
  <a href="./docs/media/routes.png"><img src="./docs/media/routes.png" alt="싱허 회선 6개의 IP 순도, 연결 성공률, 평균 지연 시간 및 연결 기록" width="800" /></a>
</p>
<p align="center"><sub>Yunjian V0.9.1 화면 · 구독과 IP 주소는 예시입니다 · 이미지를 클릭하면 확대됩니다</sub></p>

<details>
<summary>도쿄 03의 7일간 연결 추이와 최근 검사 결과 보기</summary>

<p align="center">
  <a href="./docs/media/trend.png"><img src="./docs/media/trend.png" alt="도쿄 03의 167회 측정 기록, 야간 연결 성공률 50%, 최근 지연 시간 28ms" width="436" /></a>
</p>

</details>

## 어떤 구독을 갱신할까요?

‘监控’에서 ‘节点’(노드) 대신 ‘订阅’(구독)을 선택하세요. 최근 **24시간, 7일, 30일, 90일, 180일, 365일** 중 원하는 기간을 비교할 수 있습니다. 영상 속 18개 노드 중 하이완은 연결이 가장 안정적이고 쑹린은 출구 IP 위험도가 가장 낮습니다.

<p align="center">
  <a href="./docs/media/subscriptions.png"><img src="./docs/media/subscriptions.png" alt="최근 7일 품질 점수는 하이완 98.2점, 쑹린 94.8점, 싱허 82점" width="780" /></a>
</p>
<p align="center"><sub>품질은 하이완이, IP 순도와 종합 점수는 쑹린이 1위입니다.</sub></p>

<details>
<summary>품질, IP 순도, 종합 점수 계산 방법 보기</summary>

| 확인할 항목 | 비교 방법 | 영상 속 결과 |
| --- | --- | --- |
| 야간 안정성 | 품질순으로 정렬한 뒤 첫 연결 성공률, 지연 시간 변동, 연결 끊김 기록 확인 | 하이완이 98.2점으로 1위 |
| 출구 IP 위험도 | IP 순도 = 100 − IPPure 위험 점수. 높을수록 위험도가 낮음 | 쑹린이 96.5점으로 1위 |
| 두 항목의 종합 평가 | 구독 종합 점수 = (품질 + IP 순도 × 2) ÷ 3 × 연결 성공률 | 쑹린이 91.5점으로 1위 |

품질과 IP 순도는 각각 점수가 있는 노드의 평균입니다. 0점은 포함하고 점수가 없는 노드는 제외합니다. ‘怎么算’에서 평가한 노드 수와 계산식을 확인할 수 있습니다. 새 공식에 따른 쑹린의 종합 점수는 (94.8 + 96.5 × 2) ÷ 3 × 95.4% ≈ 91.5점입니다.

</details>

## 다른 구독에서 예비 회선 선택하기

하이완의 도쿄 01을 첫 번째로, 쑹린의 오사카 02를 두 번째로 지정합니다. 도쿄가 끊기면 Clash는 AI 규칙에 해당하는 새 연결을 오사카로 보내고, 도쿄가 복구되면 다시 전환합니다. ‘仅 AI’(AI만)를 선택하면 일반 웹 트래픽은 기존 규칙을 따릅니다.

<p align="center">
  <a href="./docs/media/failover.png"><img src="./docs/media/failover.png" alt="도쿄 01이 우선순위 1번으로 유지되지만 상단의 현재 회선은 오사카 02로 전환됨" width="780" /></a>
</p>
<p align="center"><sub>상단에는 사용 중인 회선이, 아래 목록에는 설정한 우선순위가 표시됩니다.</sub></p>

<details>
<summary>도쿄에서 오사카로 전환한 뒤 다시 돌아온 기록 보기</summary>

<p align="center">
  <a href="./docs/media/switches.png"><img src="./docs/media/switches.png" alt="22:12:00에 주 회선 검사 실패 후 22:12:04에 예비 회선으로 전환, 22:14:01에 복구 후 22:14:04에 주 회선으로 복귀" width="700" /></a>
</p>

PC에서 장애와 복구는 Clash가 감지한 시각으로, 회선 전환은 Yunjian이 확인한 시각으로 기록합니다. Yunjian을 종료한 동안의 전환은 기록되지 않습니다.

</details>

## 세 단계로 시작하기

1. **회선 검사.** Clash Verge Rev에서 불러온 구독을 선택하고 ‘检测’(검사)을 누르세요. ‘设置 → 线路’에서 구독 URL이나 YAML 파일을 추가할 수도 있습니다. 별도 Mihomo 프로세스에서 검사하므로 사용 중인 회선은 그대로 유지됩니다.
2. **모니터링 시작.** ‘监控 → 监控设置’에서 구독이나 노드를 선택해 모니터링을 시작하세요. 기록이 쌓이면 ‘订阅’에서 순위를 비교하고 ‘查看节点’에서 노드별 결과를 확인하세요.
3. **우선순위 지정.** 노드를 우클릭해 ‘加入 AI 主备’를 선택하고 드래그해서 순서를 정하세요. ‘仅 AI’와 ‘本机 Clash’를 선택한 뒤 ‘保存并应用’(저장 및 적용)을 누르세요.

PC에서는 Clash Verge Rev의 규칙 모드, AI 라우팅 규칙, `AI-固定节点` 선택 그룹이 필요합니다. [QNAP NAS 설정](./docs/guide.zh-CN.md#nas-主备)과 [Shadowrocket 구성 내보내기](./docs/guide.zh-CN.md#ipad-和-iphone-小火箭)도 지원합니다.

## 설치 및 업데이트

Windows 10 또는 11 x64와 별도의 구독이나 노드 설정이 필요합니다. 앱은 중국어로 표시됩니다. ‘设置 → 更新’에서 직접 업데이트를 확인하거나 백그라운드에서 자동으로 다운로드하고 검증하도록 설정할 수 있습니다. 완전히 종료하면 업데이트가 설치되며, 트레이로 최소화하면 모니터링이 계속됩니다.

구독, 설정, 기록은 PC에 저장됩니다. 검사에는 소량의 데이터가 사용되며 검사 대상 노드의 출구 IP가 외부 검사 서비스에 전달됩니다. 공개 이슈에 구독 링크, QR 코드, 원본 로그를 올리지 마세요.

---

<p align="center"><a href="https://github.com/oooing/node-quality/releases/download/v0.9.10/Yunjian_0.9.10_x64-setup.exe">Windows x64 다운로드</a> · <a href="https://github.com/oooing/node-quality/releases/tag/v0.9.10">릴리스 노트</a> · <a href="./docs/guide.zh-CN.md#运行与构建">소스에서 빌드(중국어)</a> · <a href="./LICENSE">라이선스 · GPL-3.0</a></p>
