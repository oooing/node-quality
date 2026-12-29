<p align="center"><a href="./README.md">简体中文</a> · <a href="./README.en.md">English</a> · <a href="./README.ja.md">日本語</a> · <strong>한국어</strong> · <a href="./README.es.md">Español</a></p>

<h1 align="center">Yunjian · 云鉴</h1>

<p align="center">Clash 구독별 품질을 비교하고 AI 트래픽에 사용할 주 회선과 예비 회선을 정하세요.</p>

<p align="center"><a href="https://github.com/oooing/node-quality/releases/download/v0.9.1/Yunjian_0.9.1_x64-setup.exe"><strong>Windows x64 다운로드 · V0.9.1</strong></a> · <a href="./docs/guide.zh-CN.md">사용 가이드(중국어)</a> · <a href="https://github.com/oooing/node-quality/releases/tag/v0.9.1">릴리스 노트</a></p>

## 90초로 보는 Yunjian

https://github.com/user-attachments/assets/df652c78-94be-4622-be0d-5368b4b21786

<p align="center"><sub>중국어 음성 · 한국어 자막</sub> · <a href="https://github.com/oooing/node-quality/releases/download/v0.9.1/Yunjian-90s-1080p.mp4">1080p 원본 다운로드(중국어)</a> · <a href="./docs/subtitles/Yunjian.ko.srt">한국어 자막 (SRT)</a></p>

## 어떤 구독을 갱신할까요?

영상에서 싱허 노드의 지연 시간은 28ms에 불과하지만 밤마다 연결이 자주 끊깁니다. 세 구독의 최근 7일 기록을 비교해 보면 연결이 안정적인 곳과 출구 IP의 위험도가 낮은 곳이 서로 다릅니다.

| 확인할 항목 | 비교 방법 | 영상 속 결과 |
| --- | --- | --- |
| 야간 안정성 | 품질순으로 정렬한 뒤 첫 연결 성공률, 지연 시간 변동, 연결 끊김 기록 확인 | 하이완이 98.2점으로 1위 |
| 출구 IP 위험도 | IP 순도 = 100 − IPPure 위험 점수. 높을수록 위험도가 낮음 | 쑹린이 96.5점으로 1위 |
| 두 항목의 종합 평가 | 구독 종합 점수 = (품질 + IP 순도 × 2) ÷ 3 | 쑹린이 95.9점으로 1위 |

영상에 나오는 구독과 IP 주소는 예시입니다. **24시간, 7일, 30일** 중 하나를 선택해 노드별 또는 구독별로 비교하고, ‘怎么算’에서 계산 내역을 확인할 수 있습니다.

## 첫 검사부터 AI 회선 자동 전환까지

1. **회선 검사.** Clash Verge Rev에서 불러온 구독을 선택하고 ‘检测’(검사)을 누르세요. ‘设置 → 线路’에서 구독 URL이나 YAML 파일을 추가할 수도 있습니다. 별도의 Mihomo 프로세스에서 검사하므로 사용 중인 회선은 그대로 유지됩니다.
2. **모니터링.** ‘监控 → 监控设置’에서 범위를 정하고 모니터링을 시작하세요. ‘订阅’에서는 구독을 비교하고 ‘节点’에서는 각 노드의 재시도, 연결 끊김, 출구 IP 변경 기록을 확인할 수 있습니다.
3. **예비 회선 설정.** 여러 구독에서 노드를 ‘AI 主备’에 추가하고 주 회선을 맨 위로 드래그하세요. ‘仅 AI’(AI만)를 선택한 뒤 ‘保存并应用’(저장 및 적용)을 누르세요. 일반 웹 트래픽에는 기존 규칙이 유지됩니다. PC에서 회선이 전환되고 복구된 시각은 ‘切换记录’에 표시됩니다.

PC에서는 Clash Verge Rev의 규칙 모드, AI 라우팅 규칙, `AI-固定节点` 선택 그룹이 필요합니다. Yunjian이 우선순위를 동기화하면 Clash가 연결을 확인하고, 장애 시 다음 회선으로 전환했다가 주 회선이 복구되면 돌아옵니다. [QNAP NAS 설정](./docs/guide.zh-CN.md#nas-主备)과 [Shadowrocket 구성 내보내기](./docs/guide.zh-CN.md#ipad-和-iphone-小火箭)도 지원합니다.

## 설치 및 업데이트

Windows 10 또는 11 x64와 별도의 구독이나 노드 설정이 필요합니다. 앱은 중국어로 표시됩니다. ‘设置 → 更新’에서 직접 업데이트를 확인하거나 백그라운드에서 자동으로 다운로드하고 검증하도록 설정할 수 있습니다. 완전히 종료하면 업데이트가 설치되며, 트레이로 최소화하면 모니터링이 계속됩니다.

구독, 설정, 기록은 PC에 저장됩니다. 검사에는 소량의 데이터가 사용되며 검사 대상 노드의 출구 IP가 외부 검사 서비스에 전달됩니다. 공개 이슈에 구독 링크, QR 코드, 원본 로그를 올리지 마세요.

---

[문제 신고](https://github.com/oooing/node-quality/issues) · [소스에서 빌드(중국어)](./docs/guide.zh-CN.md#运行与构建) · [라이선스 · GPL-3.0](./LICENSE)
