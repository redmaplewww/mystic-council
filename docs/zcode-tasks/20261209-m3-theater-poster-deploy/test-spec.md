# 对应测试文档：M3 —— 三幕直播剧场 + 分身逐年流式星轨 + 3:4 分享海报 + 精装 PDF 命书 + Docker 生产部署

## 0. 元信息

- **对应开发文档**：`./dev-spec.md`
- **日期 / 版本**：`2026-12-09 / v1.0`
- **测试范围**：后端增量流式进度测试 / 健康检查与精装打印页 API 测试 / 前端剧场与 3:4 海报脚本静态检查 / Docker 与 `.env.example` 完备性检查 / i18n 对称性 / 全量回归

---

## 1. 测试环境与数据隔离约束

- **运行环境**：`F:\Antigravity\mystic-council\.venv\Scripts\python.exe`
- **隔离红线**：全程 `MYSTIC_FAKE_LLM=1`，使用 `tmp_path` 隔离 SQLite 与归档目录，不发真实外部邮件或网络请求。

---

## 2. 需求↔用例追溯矩阵（REQ ↔ TC Matrix）

| 用例编号 | 映射需求 | 测试层级 | 测试场景简述 | 预期判定标准（Pass Criteria） |
|---|---|---|---|---|
| `TC-01` | `REQ-01` | 静态/前端 | 议会三幕阶段指示器、动态票仓条与少数派卷轴锚点 | `index.html`/`app.js`/`style.css` 含三幕指示器、动态票仓条、驳斥/附议徽章、少数派警示录与海报/PDF 按钮 |
| `TC-02` | `REQ-02` | 集成 | 分身 3–5 年推演逐年写入 `progress["partial_years"]` 与完成邮件通知安全钩子 | 推演过程中 `progress.partial_years` 逐年递增至目标年数；`send_run_complete_email` 无 Key 时不抛异常 |
| `TC-03` | `REQ-03` | 静态/语法 | 3:4 (`1080×1440`) 分享海报模块完整性与 JS 语法 | `poster.js` 导出 `MysticPoster`、含 `1080`/`1440`、`renderCouncilPoster`、`renderStarPathPoster`、`downloadPoster`，`node --check` 退出码 `0`，且被 `index.html`/`avatar.html`/`demo.html` 引用 |
| `TC-04` | `REQ-04` | 集成/静态 | `/api/report/{sid}/printable` 精装命书页与归属校验 + `@media print` | 合法归属用户访问返回 200 HTML（含封面、多数/少数派、免责声明、`window.print`、`@media print`）；他用户/未登录返回 401/404；`avatar-theme.css` 含 `@media print` |
| `TC-05` | `REQ-05` | 集成/静态 | `/healthz` 端点、Dockerfile、docker-compose.yml 与 `.env.example` 检查 | `GET /healthz` 免登返回 200 且含全部约定字段；`Dockerfile` 含非 root 与 `HEALTHCHECK`；`docker-compose.yml` 默认公网安全开关；`.env.example` 覆盖全部核心环境变量且无真实密钥 |
| `TC-06` | `REQ-06` | 单元/语法 | i18n 词典对称纯净性 & 全部前端 JS 语法通过 | `zh.json`/`en.json` key 100% 一致、`en.json` 零残留中文；`poster.js`/`auth.js`/`i18n.js`/`app.js`/`avatar.js` 全部 `node --check` 为 `0` |
| `TC-07` | `REQ-06` | 全量回归 | 既有 106 项 + 新增 M3 全部测试通过 | `pytest tests/ -q --tb=short` 退出码 `0`，0 failed |

---

## 3. 必跑验证命令清单（Definition of Done）

```powershell
$env:MYSTIC_FAKE_LLM="1"
.\.venv\Scripts\python.exe -m pytest tests/test_m3_theater_poster_deploy.py -q --tb=short
.\.venv\Scripts\python.exe -m pytest tests/ -q --tb=short
.\.venv\Scripts\python.exe -m compileall -q src/
foreach ($f in @("poster.js","auth.js","i18n.js","app.js","avatar.js")) { node --check "web\static\$f" }
```
