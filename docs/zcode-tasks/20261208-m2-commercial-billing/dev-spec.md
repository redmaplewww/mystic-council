# 开发文档：M2 —— 公网无密码登录 + Credits 账本付费墙 + Stripe/Creem 支付 + 每日一签与合规页

## 0. 元信息

- **任务名称**：`M2: 公网安全鉴权与 Email OTP 无密码登录、Credits 预占/回退账本、Stripe+Creem+Mock 支付适配器、每日一签、定价页与合规三件套`
- **日期 / 版本**：`2026-12-08 / v1.0`
- **目标仓库**：`F:\Antigravity\mystic-council`
- **配套测试文档**：`./test-spec.md`（与本文档 `REQ-01..REQ-07` 一一映射）
- **仓库规则约束**：
  - 严禁破坏 M0/M1 已通过的 97 项既有测试；`MYSTIC_BILLING_ENFORCED` 默认为 `"false"`、`MYSTIC_LOCAL_MODE` 默认为 `"true"`（仅回环直连可用），公网部署通过环境变量切换为 `MYSTIC_BILLING_ENFORCED=true` & `MYSTIC_LOCAL_MODE=false`。
  - 严禁接入 Paddle；支付适配器仅实现 `Stripe`（一次性 `mode="payment"`）、`Creem` 与受控 `Mock`。
  - 严禁硬编码真实支付密钥、Webhook Secret 或个人隐私；全部凭据仅从环境变量读取。
  - 严禁擅自 `git push`。

---

## 1. 背景、目标与非目标（Scope & Non-Goals）

### 1.1 背景与要解决的问题
M0（AGPL 清零）与 M1（统一玄墨古金视觉、Landing/Demo、全栈中英双语、安全护栏）已完成。要让海外/华人公网用户真正注册并掏出 `\$9.99–\$39.99`，还缺少商业化核心底座：
1. 公网无密码低摩擦登录（Email 6 位验证码）与公网禁止本机免登门禁 + GDPR 一键删档导出；
2. 原子级 Credits 钱包、流水账本、预占/核销/异常自动回退与单任务 LLM 调用熔断；
3. Stripe Checkout + Creem 双通道一次性点数包收款（含严格 HMAC Webhook 验签与幂等入账）+ 本地 Mock 开关；
4. 免费「每日一签 / Daily Oracle」高频留存钩子、`/pricing` 套餐页、3 处黄金 Upsell 卡片及 `/legal/*` 合规三件套页。

### 1.2 明确非目标（Non-Goals）
- 不实现自动续费订阅（Subscription）；全部走一次性 Credits 点数包以彻底压低玄学类目 Chargeback 风险。
- 不做 3:4 Canvas 分享海报、PDF 命书打印排版、分身逐年流式 SSE/邮件通知与 Dockerfile（留待 M3）。

---

## 2. 代码现状锚点（Verified Codebase Context）

| 文件路径 | 当前职责 | 关键符号 / 行号 | 变更类型 |
|---|---|---|---|
| `src/mystic/api/auth.py` | 账号注册/登录/本机免登 | `current_user` (L37), `local_session` (L64), `COOKIE_NAME` (L18) | 修改 |
| `src/mystic/api/memory_store.py` | SQLite 持久化层 | `_conn` (L21-L100), `users`, `auth_sessions`, `profiles`, `sessions` | 修改 |
| `src/mystic/billing/catalog.py` | 套餐价目表与动作扣费标准（单一真相源） | 新建 | 新增 |
| `src/mystic/billing/credits.py` | Credits 钱包、欢迎礼、预占/核销/回退事务 | 新建 | 新增 |
| `src/mystic/billing/payments.py` | `PaymentProvider` 抽象 + `Stripe`/`Creem`/`Mock` 适配器与 HMAC 验签 | 新建 | 新增 |
| `src/mystic/api/billing.py` | `/api/billing/*` 与 `/api/daily-oracle` 路由 | 新建 | 新增 |
| `src/mystic/api/rate_limit.py` | 内存滑动窗口限流器（IP + user_id） | 新建 | 新增 |
| `src/mystic/llm.py` | LLM 调用封装 | 增加单任务最大调用数熔断器 `CostLimitExceededError` | 修改 |
| `src/mystic/api/app.py`, `solo.py`, `avatar.py` | 主路由、议会 WS、单派详卦、赛博分身 | 挂载 billing 路由、`/pricing`、`/legal/*`；接入预占/402/回退 | 修改 |
| `web/static/pricing.html`, `legal.html` | 套餐充值与钱包流水页 / 中英合规三件套页 | 新建 | 新增 |
| `web/static/auth.js`, `i18n/zh.json`, `i18n/en.json`, `index.html`, `avatar.html`, `app.js`, `avatar.js` | 登录弹窗、余额徽章、每日一签卡片、402 付费墙弹窗、3 处 Upsell | 修改 | 修改 |
| `tests/test_m2_commercial_billing.py` | M2 专项自动化测试 | 新建 | 新增 |

---

## 3. 编号需求清单（Requirements）

- **REQ-01（公网安全门禁、Email OTP 无密码登录与 GDPR 隐私权）**
  - 新增环境变量 `MYSTIC_LOCAL_MODE`（默认 `"true"` 仅允许回环直连；当为 `"false"` 时，`POST /api/auth/local` 一律返回 HTTP `403`）。
  - `memory_store.py` 开启 SQLite WAL 模式（`PRAGMA journal_mode=WAL; PRAGMA busy_timeout=5000;`），为 `users` 表兼容补充 `email TEXT UNIQUE` 列，并新增 `email_otp_codes(id, email, code_hash, expires_at, attempts, used, created_at)` 表。
  - `src/mystic/api/auth.py` 新增：
    - `GET /api/auth/providers`：返回 `{"local_mode": bool, "email_otp": True, "google_oauth": bool}`。
    - `POST /api/auth/otp/request`：校验合法邮箱格式、60s 同邮箱冷却期、生成 6 位数字 OTP 并存哈希（10 分钟有效）。发信逻辑抽象为 `send_otp_email(email, code, locale)`：配置 `RESEND_API_KEY` 时调用 Resend HTTP API，否则日志脱敏记录；**仅当 `MYSTIC_OTP_DEV_ECHO=1`（测试/本地调试）时才在响应体返回 `dev_code`，默认与公网模式绝不返回明文验证码**。
    - `POST /api/auth/otp/verify`：校验 `email` + `code`（单码最多错 5 次锁定防爆破），成功则按 email 查找或自动创建用户、幂等发放新手 **30 Credits**，并签发 `mc_session` Cookie 返回 `{"user": ..., "wallet": ...}`。
    - `GET /api/auth/export`：登录后导出该用户的档案、会话、分身画像与钱包流水 JSON。
    - `DELETE /api/auth/account`：登录后彻底清除该用户全部数据库记录（含 `profiles`/`sessions`/`chat_messages`/`avatar_*`/`user_wallets`/`credit_ledger`/`payment_orders`/`auth_sessions`/`users`）并清除 Cookie。

- **REQ-02（Credits 账本、单一真相源价目表与预占/回退原子事务）**
  - `src/mystic/billing/catalog.py` 定义：
    - 3 档一次性套餐（`PACKS`）：
      - `starter`: `amount_cents=999` (`\$9.99`), `credits=100`
      - `oracle`: `amount_cents=1999` (`\$19.99`), `credits=260`, `popular=True`
      - `blueprint`: `amount_cents=3999` (`\$39.99`), `credits=600`
    - 动作扣费表（`ACTION_COSTS`）：
      - `daily_oracle`: `0`
      - `avatar_build_calibrate`: `0`
      - `council_quick3`: `10`
      - `solo_cast`: `10`
      - `council_6`: `40`
      - `council_24`: `80`
      - `avatar_decision_read`: `30`
      - `avatar_decision_choose`: `80`
      - `avatar_panorama`: `180`
      - `avatar_chat`: `1`
    - 辅助函数 `council_action_for_count(school_count: int) -> tuple[str, int]`：`<=3` → `("council_quick3", 10)`，`<=6` → `("council_6", 40)`，`>6` → `("council_24", 80)`；`recommend_pack(missing_credits: int) -> str`。
  - `src/mystic/billing/credits.py` 实现线程/事务安全操作（基于 SQLite `BEGIN IMMEDIATE`）：
    - `ensure_welcome_credits(user_id) -> int`：幂等赠送 30 Credits（写 `welcome_bonus` 流水，重复调用不重复送）。
    - `get_wallet(user_id) -> dict`：返回 `balance`、`recent_ledger`、`recent_orders`。
    - `grant_credits(user_id, credits, action, ref_id, note)`：幂等加分（同一 `(user_id, action, ref_id)` 重放直接返回原余额不重复入账）。
    - `reserve_credits(user_id, action, amount, ref_id)`：原子校验 `balance >= amount` 并扣减，余额不足抛 `InsufficientCreditsError(required, balance, recommended_pack)`。
    - `commit_reservation(user_id, ref_id)` 与 `refund_reservation(user_id, ref_id, reason)`：幂等提交或全额退回（对同一 `ref_id` 重复调用 refund 绝不双倍退款）。

- **REQ-03（Stripe Checkout + Creem + Mock 支付适配器与严格 Webhook 验签）**
  - `src/mystic/billing/payments.py` 定义 `PaymentProvider` 抽象接口与 3 个实现：
    - `StripeProvider`：通过 `httpx` 调用 `https://api.stripe.com/v1/checkout/sessions`（`mode="payment"`，附 `metadata[order_id]`、`metadata[user_id]`、`metadata[pack_id]`、`payment_intent_data[statement_descriptor]="MYSTIC COUNCIL"`）；实现标准 `verify_stripe_signature(payload: bytes, sig_header: str, secret: str, tolerance_sec: int = 300) -> bool`（解析 `t=...,v1=...`，HMAC-SHA256 常量时间比对 `hmac.compare_digest`）。
    - `CreemProvider`：通过 `httpx` 调用 Creem Checkout API（从环境变量 `CREEM_API_KEY`、`CREEM_API_BASE`、`CREEM_PRODUCT_MAP` JSON 映射获取产品 ID）；实现 `verify_creem_signature(payload: bytes, sig_header: str, secret: str) -> bool`（HMAC-SHA256 常量时间比对）。
    - `MockProvider`：仅当 `MYSTIC_PAYMENT_MOCK=1` 启用，返回站内模拟确认链接 `/pricing?mock_order={order_id}`。
  - `src/mystic/api/billing.py` 暴露：
    - `GET /api/billing/catalog`
    - `GET /api/billing/wallet`（需登录）
    - `POST /api/billing/checkout`（需登录，创建 `pending` 订单并返回 `checkout_url`）
    - `POST /api/billing/webhook/stripe`（验签失败返回 400；`checkout.session.completed` 幂等标记 `paid` 并入账 Credits）
    - `POST /api/billing/webhook/creem`（验签失败返回 400；`checkout.completed` 幂等标记 `paid` 并入账 Credits）
    - `POST /api/billing/mock/complete/{order_id}`（需登录且 `MYSTIC_PAYMENT_MOCK=1`，否则返回 403；走与 Webhook 相同的幂等入账函数）。

- **REQ-04（单任务 LLM 成本熔断、限流与核心业务扣费/回退接入）**
  - `src/mystic/llm.py` 使用 `contextvars.ContextVar` 增加单任务调用计数器与上限熔断（默认 `MYSTIC_MAX_CALLS_PER_TASK=180`），超限抛 `CostLimitExceededError`。
  - `src/mystic/api/rate_limit.py` 实现轻量内存滑动窗口限流器（测试可通过环境变量关闭或设大阈值），应用于 OTP 请求、支付下单等敏感接口。
  - 在 `app.py`（`/ws/{sid}`）、`solo.py`（`/api/solo/cast`）、`avatar.py`（`/decision/read`、`/decision/choose`、`/panorama/start`）接入统一扣费封装：
    - 仅当 `MYSTIC_BILLING_ENFORCED=true` 时执行强门禁扣费（默认 `false` 兼容旧测试）；
    - 余额不足时：HTTP 返回 `402` + `{"error_code": "INSUFFICIENT_CREDITS", "required": ..., "balance": ..., "recommended_pack": ...}`；WebSocket 发送 `{"kind": "payment_required", "required": ..., "balance": ..., "recommended_pack": ...}` 并结束，不触发 LLM；
    - 执行异常（含 LLM 报错或熔断）时自动调用 `refund_reservation` 全额退回 Credits。

- **REQ-05（高频留存：免费「每日一签 / Daily Oracle」）**
  - `memory_store.py` 新增 `daily_oracle_logs(user_id, day, payload, created_at, PRIMARY KEY(user_id, day))`。
  - `GET /api/daily-oracle?locale=zh|en`（需登录，0 Credits）：
    - 按 `sha256(f"{user_id}:{YYYY-MM-DD}:daily")` 确定性抽取 1 张塔罗（78 牌库）或 1 支观音灵签（100 签库），产出中英双语的签文标题、核心启示、3 条今日宜/忌（基于确定性模板，零 LLM 消耗！），并计算连续打卡天数 `streak`；
    - 同一用户同一天重复访问直接返回缓存记录（幂等）。

- **REQ-06（商业化前端页面、登录弹窗、余额徽章、Upsell 与合规三件套）**
  - 新增 `web/static/pricing.html`（挂 `GET /pricing`）：展示 3 档点数包（清晰标明「无隐藏自动续费 / No Hidden Subscriptions」）、动作 Credits 价目表、支付方式选择（Stripe / Creem / Mock 测试开关）、以及登录用户的钱包余额与近期流水表。
  - 新增 `web/static/legal.html`（同时挂 `GET /legal/terms`、`GET /legal/privacy`、`GET /legal/refund`）：中英双语完整服务条款、GDPR 隐私说明、退款与故障秒退 Credits 政策，显著标明 *For entertainment and personal reflection only*。
  - 更新 `web/static/auth.js` 与导航栏（`index.html`、`avatar.html`、`landing.html`、`pricing.html`）：
    - 右上角增加 **Credits 余额徽章**（点击进 `/pricing`）与 **账户/登录按钮**；
    - 弹窗支持 **Email 6 位验证码无密码登录**（公网模式自动隐藏免登入口）、一键导出个人数据、一键注销删档；
    - 前端统一捕获 HTTP `402` / WS `payment_required` 并弹出柔和解锁 Modal（展示所需点数、余额、推荐点数包及直达 `/pricing` 按钮）；
    - 在 `/app/oracles` 顶部增加免费「每日一签」卡片；在 `/app/twin` 增加「五层建档与历史校准：永久免费」提示与「平行人生 A/B 路线对比」复购引导卡；同步扩充 `i18n/zh.json` 与 `i18n/en.json`（保持 100% key 对称与 `en.json` 无中文残留）。

- **REQ-07（M2 专项测试与全量回归）**
  - 编写 `tests/test_m2_commercial_billing.py` 覆盖 `test-spec.md` 全部 `TC-01..TC-08`，并跑通全量 `pytest tests/ -q --tb=short`（既有 97 项 + 新增 M2 测试）与 `compileall`、`node --check`。

---

## 4. 逐文件实施清单

1. `src/mystic/api/memory_store.py`（修改）：开启 SQLite WAL，扩充 `users.email` 与新增 `email_otp_codes`、`user_wallets`、`credit_ledger`、`payment_orders`、`daily_oracle_logs` 表及 GDPR 删档/导出函数。
2. `src/mystic/billing/__init__.py`、`catalog.py`、`credits.py`、`payments.py`（新增）。
3. `src/mystic/api/rate_limit.py`、`src/mystic/api/billing.py`（新增）。
4. `src/mystic/api/auth.py`（修改）：`MYSTIC_LOCAL_MODE` 门禁 + OTP 申请/校验 + 导出/删档 + providers 接口。
5. `src/mystic/llm.py`（修改）：单任务 LLM 调用次数熔断器。
6. `src/mystic/api/app.py`、`solo.py`、`avatar.py`（修改）：挂载 `/pricing`、`/legal/*`、billing router；接入预占/402/异常回退。
7. `web/static/pricing.html`、`web/static/legal.html`（新增）。
8. `web/static/auth.js`、`index.html`、`avatar.html`、`app.js`、`avatar.js`、`landing.html`、`i18n/zh.json`、`i18n/en.json`（修改）。
9. `tests/test_m2_commercial_billing.py`（新增）。
