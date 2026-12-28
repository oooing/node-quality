# 云鉴的 AI 分流域名

0.3.61 版在 2026 年 12 月 28 日核对了下列资料。内置清单有 141 条域名后缀，各端共用 [同一份清单](../backend/ai_domains.py)。后缀匹配包含域名自身和下级域名，例如 metaaivm.com 同时覆盖 hatch.metaaivm.com。

| 公司 | 规则数 | 覆盖范围与资料 |
| --- | ---: | --- |
| Meta | 8 | [Muse SDK 的连接地址](https://github.com/meta/muse-gadget-sdk/blob/main/linux/AGENTS.md#L432)、[Meta AI、Muse、Llama 等](https://github.com/v2fly/domain-list-community/blob/master/data/meta-ai) |
| OpenAI | 17 | [ChatGPT 网页及 App 的网络要求](https://help.openai.com/en/articles/9247338-network-recommendations-for-chatgpt-errors-on-web-and-apps)、[语音、静态资源与 API](https://github.com/v2fly/domain-list-community/blob/master/data/openai) |
| Anthropic | 17 | [Claude 桌面版](https://code.claude.com/docs/en/desktop#network-access-requirements)、[Claude Code](https://code.claude.com/docs/en/network-config)、[内容托管等服务](https://github.com/v2fly/domain-list-community/blob/master/data/anthropic) |
| Google | 99 | [Gemini Code Assist](https://docs.cloud.google.com/gemini/docs/codeassist/set-up-gemini)、[Antigravity](https://antigravity.google/docs/business/networking/)、[Vertex AI 地区端点](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/learn/locations)、[Gemini、AI Studio、NotebookLM 和 Flow 等](https://github.com/v2fly/domain-list-community/blob/master/data/google-deepmind) |

## 在哪查看，怎样生效

1. 在「AI 主备 → 分流域名」选择设备，搜索公司、域名或网址。搜索只在客户端运行。电脑和 NAS 显示内核报告的规则，已有自定义域名也可能出现在表内。小火箭展示下一次发布的内容。
2. 返回「AI 主备」，核对主备顺序，选择同步目标，点「保存并应用」。只会更新所选目标。安装、浏览、保存草稿和定期刷新订阅均保留旧规则。恢复旧版配置也保留当时的域名范围。
3. 小火箭选择「仅小火箭」，沿用原发布方式。发布成功后，手机连回家庭网络，在小火箭的「配置」里点 Yunjian.conf 并选择「更新」。首页刷新订阅只更新节点。要核对一次请求的实际选线，请查看手机的代理日志。

## 哪些流量继续按原规则处理

这份清单聚焦 AI 服务。厂商的防火墙放行清单还涉及共用登录、验证码、统计和内容分发服务。为避免改动其他网站的选线，云鉴不会将 google.com、googleapis.com、gstatic.com、facebook.com、graph.facebook.com、fbcdn.net、auth0.com 等整站新增到 AI 分流。原配置里已有的规则仍然保留。共用服务、个别动态地址和新上线的域名可能需要结合实际请求单独核对。

同一主备顺序下，每台设备独立检测连通性和选择线路。域名命中主备只能确定该请求交给哪个代理组，无法保证登录、应用接口或会话一定成功。原来排在 AI 规则之前的例外仍优先匹配。

部分服务域名参考 [v2fly/domain-list-community](https://github.com/v2fly/domain-list-community) 的公开数据，见 [MIT 许可](../resources/licenses/v2fly-domain-list-community-LICENSE.txt)。
