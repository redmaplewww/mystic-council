# 开发文档：M3 —— 三幕直播剧场 + 分身逐年流式星轨 + 3:4 分享海报 + 精装 PDF 命书 + Docker 生产部署

## 0. 元信息

- **任务名称**：`M3: 议会三幕直播剧场、分身逐年流式输出与完成邮件通知、3:4 玄墨古金分享海报、精装 PDF 命书打印排版及 Docker 生产部署包`
- **日期 / 版本**：`2026-12-09 / v1.0`
- **目标仓库**：`F:\Antigravity\mystic-council`
- **配套测试文档**：`./test-spec.md`（与本文档 `REQ-01..REQ-06` 一一映射）
- **仓库规则约束**：
  - 严禁破坏 M0/M1/M2 已通过的 106 项既有测试；严禁修改既有测试断言。
  - 严禁引入新的前端打包构建工具，继续保持原生 HTML/CSS/JS 零构建架构。
  - 严禁把 `.bsp` 二进制或任何真实密钥提交入仓；`.env.example` 全部使用占位符。
  - 严禁擅自 `git push`。

---

## 1. 背景与目标（Goals）

M0（AGPL 清零）、M1（双语 + 统一玄墨古金界面 + Landing/Demo + 安全护栏）、M2（OTP 登录 + Credits 账本 + Stripe/Creem/Mock + 每日一签 + 定价/合规页）均已验收通过。M3 聚焦**“上线前的最后一块拼图：极致沉浸体验 + 裂变传播 + 收藏级交付 + 一键生产部署”**：
1. **议会三幕直播剧场**：把 82 秒议会等待变成可视化三幕剧场（第 1 幕起盘落座亮徽章 → 第 2 幕当庭交锋带驳斥/附议徽章 + 顶部实时动态票仓条 → 第 3 幕议长落槌与封蜡少数派警示录）。
2. **赛博分身逐年流式输出 + 离场邮件通知**：后端每推演完 1 年立刻将增量年度记录写入 `progress["partial_years"]`，前端在 `status == "running"` 时即可实时渲染已完成年份卡片与星轨，不再干等 4 分半；任务完成时若用户绑定邮箱则可选触发完成通知邮件（抽象发送器，无 Key 时安全跳过/脱敏记日志）。
3. **3:4 竖版玄墨古金分享海报生成器（`web/static/poster.js`）**：纯前端 Canvas 导出 `1080×1440` 高清 PNG（零后端算力），支持「议会裁决卡」与「5 年星轨卡」双模板、中英双语、含投票比/最犀利少数派金句/年度关键词/品牌域名与装饰罗盘。
4. **精装 PDF 命书打印排版**：提供一键“导出精装 PDF 命书”能力（对议会报告与赛博分身推演均提供专用玄墨/典雅纸质打印 `@media print` 视图或 `/api/report/{sid}/printable` 精装排版页，含封面、排盘总览、多数/少数派纪要、免责声明并支持浏览器 `window.print()` 另存 PDF）。
5. **生产级部署与健康检查**：新增 `GET /healthz`、生产 `Dockerfile`、`docker-compose.yml`、全量商业化 `.env.example`。

---

## 2. 代码现状锚点（Verified Codebase Context）

| 文件路径 | 当前职责 | 关键符号 / 行号 | 变更类型 |
|---|---|---|---|
| `src/mystic/avatar/decision_tree.py` | 赛博分身 3–5 年逐年推演 | `save` (L227), `progress` (L234), 逐年循环 (L286-L333), 完成 (L412) | 修改 |
| `src/mystic/api/avatar.py` | 分身推演任务启动与轮询接口 | `choose` / `trajectory` / `avatar_runs` 轮询返回 | 修改 |
| `src/mystic/api/app.py` | FastAPI 主应用与报告路由 | `/api/report/{sid}`, 新增 `/healthz`, `/api/report/{sid}/printable` | 修改 |
| `web/static/poster.js` | 纯前端 3:4 (`1080×1440`) 玄墨古金分享海报 Canvas 生成器 | 新建 | 新增 |
| `web/static/app.js`, `index.html`, `style.css` | 议会三幕直播剧场、顶部动态票仓条、少数派封蜡卡、一键生成海报与导出 PDF 命书 | 修改 | 修改 |
| `web/static/avatar.js`, `avatar.html`, `avatar-theme.css` | 逐年流式星轨增量渲染、离场邮件通知提示、5 年星轨分享海报与 PDF 命书打印 | 修改 | 修改 |
| `web/static/i18n/zh.json`, `web/static/i18n/en.json` | 补齐 M3 新增剧场/海报/PDF 双语文案（保持 100% key 对称、en.json 零中文残留） | 修改 | 修改 |
| `Dockerfile`, `docker-compose.yml`, `.env.example` | 生产容器构建、数据卷与完整环境变量模板 | 新增/更新 | 新增/修改 |
| `tests/test_m3_theater_poster_deploy.py` | M3 专项自动化测试 | 新建 | 新增 |

---

## 3. 编号需求清单（Requirements）

- **REQ-01（议会三幕直播剧场 UX 升级）**
  - 在 `web/static/index.html`、`style.css`、`app.js` 升级议会直播视图：
    - 顶部常驻**三幕阶段指示器**（`一 · 诸派落座起盘` → `二 · 当庭对抗交锋` → `三 · 议长落槌定音`；英文：`I. Casting & Seating` → `II. Live Debate` → `III. Verdict & Dissent`）与**动态立场票仓条**（随各派 `reading`/`debate`/`vote` 事件实时更新 `赞成 / 观望 / 反对` 比例，零闪烁）；
    - 辩论发言卡片清晰展示 `⚔️ 驳斥` / `🤝 附议` / `⚖️ 坚持` 语义徽章；
    - 终局报告区高亮渲染独立暗红金边**「少数派警示录 / Dissenting Opinion」**卷轴卡片，并在底部提供「生成 3:4 裁决海报」与「导出精装 PDF 命书」按钮。

- **REQ-02（赛博分身逐年流式输出与完成邮件通知）**
  - 修改 `src/mystic/avatar/decision_tree.py`：在逐年推演循环中，每完成 1 年（`annual`）即把该年结构化数据追加进 `progress["partial_years"]` 并落库保存（不影响最终 `timeline` 结构）。
  - `GET /api/avatar/trajectory/{run_id}` 在 `status == "running"` 时同步返回 `progress.partial_years`；前端 `web/static/avatar.js` 轮询检测到新增年份时**实时点亮并增量渲染**已完成年份卡片与进度提示（不再干等全部年份跑完），同时展示“后台持续推演中，可离场并在完成后接收邮件通知”开关/提示。
  - 新增 `src/mystic/api/notify.py`（或在 `auth.py` 复用 Resend 发信抽象）：导出 `send_run_complete_email(email, run_id, title, locale)`；当推演完成且用户已绑定邮箱并开启通知时安全触发（未配置 `RESEND_API_KEY` 时记录脱敏日志不报错，绝不阻塞主流程）。

- **REQ-03（纯前端 3:4 玄墨古金分享海报生成器 `web/static/poster.js`）**
  - 新增 `web/static/poster.js`，导出 `window.MysticPoster`：
    - `renderCouncilPoster(data, locale) -> HTMLCanvasElement`（`1080×1440`）：玄墨底纹 `#0c1519` + 双层古金边框 `#d4b77b` + 装饰星盘几何 + 问题摘要 + 动态比例票仓条 + 议长一句话判词 + 暗红金边「少数派最犀利异见」+ 品牌落款与域名水印；
    - `renderStarPathPoster(data, locale) -> HTMLCanvasElement`（`1080×1440`）：玄墨古金卡片 + 路线标题 + 3–5 年曲线星轨与年份关键词节点 + 综合气运签文 + 品牌落款与域名水印；
    - `downloadPoster(canvas, filename)` 与弹窗预览（支持一键下载 PNG，兼容中英双语）。
  - 接入 `index.html`/`app.js`（议会终局页）与 `avatar.html`/`avatar.js`（赛博分身推演结果页），以及 `/demo` 页可试玩生成海报。

- **REQ-04（精装 PDF 命书打印排版）**
  - 新增 `GET /api/report/{sid}/printable?locale=zh|en`（需登录且校验归属）：返回一份排版精良、自包含 HTML/CSS 的**精装命书打印页**（包含典雅封面标题、问事信息、确定性排盘摘要、议会多数派综述、少数派异见书、全部门派精华与底部合规免责声明；内置 `@media print` 浅色典雅纸质/双模式分页控制与顶部「保存为 PDF / Save as PDF」`window.print()` 按钮）。
  - 为赛博分身推演结果页（`avatar.html` + `avatar-theme.css`）完善 `@media print` 精装打印样式与「导出精装 PDF 命书 / Export Blueprint PDF」按钮（自动隐藏侧边栏与操作按钮、干净分页、保留星轨与全部年度纪要及免责声明）。

- **REQ-05（生产级 Docker 部署包、`/healthz` 健康检查与 `.env.example`）**
  - 在 `src/mystic/api/app.py` 新增 `GET /healthz`（免登录公开端点）：返回 HTTP `200` 及 JSON `{"status": "ok", "version": "0.1.0", "db_wal": bool, "local_mode": bool, "billing_enforced": bool, "ephemeris_ready": bool}`。
  - 新增生产级 `Dockerfile`（基于 `python:3.12-slim`，非 root 用户运行、预装 `mystic-council[ziwei-py]`、暴露 `8420` 端口、内置 `HEALTHCHECK` 探测 `/healthz`、支持挂载 `/app/archives` 与 `/app/ephemeris` 持久化卷）。
  - 新增 `docker-compose.yml`（默认生产安全配置：`MYSTIC_LOCAL_MODE=false`、`MYSTIC_BILLING_ENFORCED=true`、`MYSTIC_PAYMENT_MOCK=0`、挂载 `./archives` 与 `./ephemeris-cache` 卷）。
  - 更新 `.env.example`：完整清晰地列出 LLM、公网安全门禁、Email OTP（Resend）、Credits 计费开关、Stripe/Creem 支付密钥与 Webhook Secret、星历缓存目录、LLM 单任务熔断上限等全部生产环境变量（全部用占位符，严禁真实密钥）。

- **REQ-06（M3 专项自动化测试 & 全量回归）**
  - 新增 `tests/test_m3_theater_poster_deploy.py` 覆盖 `test-spec.md` 全部 `TC-01..TC-07`；
  - 全量 `pytest tests/ -q --tb=short`（既有 106 项 + 新增 M3 测试）100% 通过，`compileall` 与全部前端 JS（含 `poster.js`）`node --check` 退出码 `0`。
