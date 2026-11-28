# 玄学议会

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

使用中文界面的个人用户，通过生辰、情境问答和历史选择建立个人画像，查看不同决策的推演结果。

## Product Purpose

赛博分身将五层用户画像与多流派会诊结合。先算当前各条道路的吉凶、机会与风险，由用户选定一条道路，再让分身按本人的性格逐年行动，查看 3–5 年的发展。产品定位为传统文化研究与娱乐用途，推演结论不构成现实决策依据。

## Operating Context

打开页面直接进入本地空间。默认沿用本机最早建立的档案，已有有效会话时继续使用对应档案。生辰与身份、性格快测、生成分身构成建档流程。已有分身进入决策推演，可切换全景人生，查看人生轨迹，进行对话、一致性校准、画像纠错，并重访推演历史。

## Capabilities and Constraints

- 前端采用原生 HTML、CSS、JavaScript，后端为 FastAPI。
- 赛博分身的独立入口为 `web/static/avatar.html`，脚本为 `avatar.js`，主题为 `avatar-theme.css`。
- 新决策先展示各条道路的吉凶。用户选路后选择 3、4 或 5 年，并明确点击开始。年度经历连续承接，记录行动、结果、事业、财务、关系和身心状态。既有分支历史保持可访问。
- 全景人生默认推演 18 年。后台任务支持轮询与恢复。
- 用户数据通过账号隔离。既有接口、画像格式和历史推演需要继续兼容。
- 用户于 2026-11-17 授权重新设计赛博分身前端，并否定旧版视觉。具体视觉风格未指定。

## Evidence on Hand

产品事实来自 README.md、当前 avatar.html、avatar.js、src/mystic/api/avatar.py 和既有测试。旧版界面截图位于 docs/img/avatar-page.png。
