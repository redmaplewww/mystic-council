# 对应测试文档：M2 —— 公网无密码登录 + Credits 账本付费墙 + Stripe/Creem 支付 + 每日一签与合规页

## 0. 元信息

- **对应开发文档**：`./dev-spec.md`
- **日期 / 版本**：`2026-12-08 / v1.0`
- **测试范围**：鉴权与安全门禁 / 原子账本与异常回退 / Webhook 真实 HMAC 验签与重放幂等 / 402 余额门禁 / LLM 成本熔断 / 每日一签幂等 / 页面与 i18n 对称性 / 全量回归

---

## 1. 测试环境与数据隔离约束

- **运行环境**：`F:\Antigravity\mystic-council\.venv\Scripts\python.exe`
- **隔离红线**：
  - 全程 `MYSTIC_FAKE_LLM=1`，使用 `tmp_path` 隔离 SQLite 数据库；严禁发真实网络请求给 Stripe/Creem/Resend。

---

## 2. 需求↔用例追溯矩阵（REQ ↔ TC Matrix）

| 用例编号 | 映射需求 | 测试层级 | 测试场景简述 | 预期判定标准（Pass Criteria） |
|---|---|---|---|---|
| `TC-01` | `REQ-01` | 集成/安全 | 公网禁 `/local`、Email OTP 登录、防爆破锁定与 GDPR 删档/导出 | `MYSTIC_LOCAL_MODE=false` 拒 `/local`(403)；OTP 登录领 30 Credits；错 5 次锁码；默认模式不回显 `dev_code`；删档后数据归零且 Cookie 失效 |
| `TC-02` | `REQ-02` | 单元/并发 | Credits 欢迎礼幂等、预占/核销、失败自动回退与重复退款幂等 | 重复领欢迎礼仍为 30；余额不足抛 `InsufficientCreditsError`；`refund_reservation` 调用 2 次只退 1 次 |
| `TC-03` | `REQ-03` | 集成/安全 | Stripe & Creem Webhook 真实 HMAC 验签、非法签名拒收与重放幂等 | 错误/缺失签名返回 400；有效 HMAC 签名正确入账对应套餐 Credits；同一 Webhook 重放 2 次余额绝不翻倍；Mock 开关关闭时返回 403 |
| `TC-04` | `REQ-04` | 集成/E2E | 扣费门禁（402 / WS `payment_required`）、异常自动退款与 LLM 调用熔断 | `MYSTIC_BILLING_ENFORCED=true` 下余额不足返回 402/WS 事件；模拟执行异常自动全额退回 Credits；超 `MYSTIC_MAX_CALLS_PER_TASK` 触发 `CostLimitExceededError` |
| `TC-05` | `REQ-05` | 集成 | 免费「每日一签 / Daily Oracle」零扣费、同日幂等与双语输出 | 余额不减少；同日请求 2 次返回完全一致的签文与 `streak >= 1`；`locale=en` 返回英文内容 |
| `TC-06` | `REQ-06` | API/静态 | `/pricing` 与 `/legal/terms|privacy|refund` 页面可达、i18n 对称纯净与 JS 语法 | 全部返回 200；含 `No Hidden Subscriptions` 与娱乐免责；`zh.json`/`en.json` key 100% 对称且 `en.json` 零残留中文；`node --check` 全过 |
| `TC-07` | `REQ-07` | 全量回归 | 既有 97 项 + 新增 M2 测试 100% 通过 | `pytest tests/ -q --tb=short` 退出码 `0`，0 failed |

---

## 3. 详细核心断言要求

### TC-01：公网安全门禁、Email OTP 与 GDPR（覆盖 `REQ-01`）
1. 设置 `MYSTIC_LOCAL_MODE="false"` 时，`POST /api/auth/local` 返回 `403`。
2. `MYSTIC_OTP_DEV_ECHO` 未设时，`POST /api/auth/otp/request` 响应 JSON **不得包含 `dev_code`**。
3. 设置 `MYSTIC_OTP_DEV_ECHO="1"` 时，请求 OTP → 故意输错 5 次 → 第 6 次即使输对也因锁定失败（400/429）；新邮箱请求 OTP → 正确校验 → 返回 200、种下 `mc_session` Cookie、钱包自动到账 `30` Credits。
4. 调用 `GET /api/auth/export` 返回 200 且含用户数据；调用 `DELETE /api/auth/account` 后再访问 `GET /api/auth/me` 返回 `401`。

### TC-02：Credits 原子账本与幂等性（覆盖 `REQ-02`）
1. 连续调用 `ensure_welcome_credits(uid)` 2 次，余额始终为 `30`。
2. `reserve_credits(uid, "council_24", 80, "ref-too-much")` 抛出 `InsufficientCreditsError`（`required=80, balance=30`）。
3. `reserve_credits(uid, "solo_cast", 10, "ref-1")` 后余额 `20` → 连续调用 `refund_reservation(uid, "ref-1", "boom")` 2 次，余额恢复为 `30`（绝不是 `40`）。

### TC-03：Stripe & Creem Webhook 验签与重放幂等（覆盖 `REQ-03`）
1. 通过 `POST /api/billing/checkout` 创建 `oracle`（260 Credits）订单拿到 `order_id`。
2. 向 `/api/billing/webhook/stripe` 发送伪造签名 → 返回 `400` 且余额不变。
3. 用测试 `STRIPE_WEBHOOK_SECRET` 构造真实 `t=<now>,v1=<hmac_sha256>` 签名头发送 `checkout.session.completed` → 返回 `200`，钱包精确增加 `260` Credits；**立刻原样重放同一 Webhook 第 2 次** → 返回 `200`，余额**不再重复增加**。
4. 同理用测试 `CREEM_WEBHOOK_SECRET` 对 `/api/billing/webhook/creem` 验证伪造签名返回 `400`、真实 HMAC 签名成功入账且重放幂等。
5. 未开启 `MYSTIC_PAYMENT_MOCK=1` 时，`POST /api/billing/mock/complete/{order_id}` 返回 `403`；开启时返回 `200` 且幂等入账。

### TC-04：402 付费门禁、异常回退与 LLM 熔断（覆盖 `REQ-04`）
1. 开启 `MYSTIC_BILLING_ENFORCED="true"`，用户仅 30 Credits 时调用需 80 Credits 的接口（如 24 派议会 WS 或分身 5 年推演）→ HTTP 返回 `402`（`error_code == "INSUFFICIENT_CREDITS"`）/ WS 收到 `kind == "payment_required"`，且余额仍为 `30`。
2. 用户发起 10 Credits 的 `/api/solo/cast`，通过 monkeypatch 模拟底层引擎/LLM 抛出异常 → 接口报错后钱包余额自动全额回退至 `30`。
3. 设置 `MYSTIC_MAX_CALLS_PER_TASK="2"`，在任务上下文内连续调用 `MysticLLM` 第 3 次时抛出 `CostLimitExceededError`。

### TC-05：免费每日一签（覆盖 `REQ-05`）
1. 开启 `MYSTIC_BILLING_ENFORCED="true"`，调用 `GET /api/daily-oracle?locale=zh` 两次，返回签文完全一致、`streak >= 1`、钱包余额零扣减。
2. 调用 `GET /api/daily-oracle?locale=en` 返回英文签文与建议。

### TC-06：前端页面与双语纯净度（覆盖 `REQ-06`）
1. `GET /pricing`、`/legal/terms`、`/legal/privacy`、`/legal/refund` 均返回 `200`。
2. `zh.json` 与 `en.json` key 集合 100% 一致，无空值，`en.json` 除语言切换标签外无中文字符。
3. `node --check` 校验 `web/static/auth.js`、`i18n.js`、`app.js`、`avatar.js` 全部退出码 `0`。

---

## 4. 必跑验证命令清单（Definition of Done）

```powershell
$env:MYSTIC_FAKE_LLM="1"
.\.venv\Scripts\python.exe -m pytest tests/test_m2_commercial_billing.py -q --tb=short
.\.venv\Scripts\python.exe -m pytest tests/ -q --tb=short
.\.venv\Scripts\python.exe -m compileall -q src/
node --check web/static/auth.js
node --check web/static/i18n.js
node --check web/static/app.js
node --check web/static/avatar.js
```

---

## 5. 反作弊约束
- 严禁 mock 掉 HMAC 验签函数或绕过真实数据库事务断言。
- 严禁修改既有测试文件的旧断言。
