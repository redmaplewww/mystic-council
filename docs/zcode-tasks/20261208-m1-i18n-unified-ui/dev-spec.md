# 开发文档：M1 —— 统一「玄墨古金」单视觉架构 + Landing/Demo + 全栈中英双语 + 安全护栏

## 0. 元信息

- **任务名称**：`M1: 统一「玄墨古金」单视觉四视图架构、品牌落地页(/)与演示馆(/demo)、全栈中英双语(i18n)、欧美6席/3席预设及高危内容安全护栏`
- **日期 / 版本**：`2026-12-08 / v1.0`
- **目标仓库**：`F:\Antigravity\mystic-council`
- **配套测试文档**：`./test-spec.md`（与本文档 `REQ-01..REQ-08` 一一映射）
- **仓库规则约束**：
  - 严禁修改 M0 已完成的 `src/mystic/engines/ephemeris.py` 及 24 派确定性排盘算法核心逻辑。
  - 严禁引入新的前端打包构建链（继续保持原生 HTML/CSS/JS 零构建架构）。
  - 严禁提前实现支付、Credits 扣费或删除既有本机免登录调试能力（属于 M2 范畴）。
  - 严禁引入国内易超时/被墙的外部字体 CDN；全部静态资源与回退字体栈须离线可用。
  - 严禁硬编码密钥或隐私数据；严禁擅自 `git push`。

---

## 1. 背景、目标与非目标（Scope & Non-Goals）

### 1.1 背景与要解决的问题
`mystic-council` 目前存在四个核心产品与出海短板：
1. **双入口割裂**：主站（`index.html` + `style.css`）与赛博分身（`avatar.html` + `avatar-theme.css`）视觉风格和导航完全割裂，陌生用户看不懂二者关系。
2. **缺少 To C 转化门面**：没有品牌落地页（`/`）和免登录交互成品演示馆（`/demo`），无法在 30 秒内用“24 派对抗辩论 + 5 年行运星轨”震住海外访客。
3. **纯中文局限**：前后端与 LLM Prompt 仅支持中文，缺少全栈 `locale: zh | en` 切换、24 门派地道英文元数据与欧美 6 席精华预设。
4. **缺少高危内容安全护栏**：尚无针对自残/医疗处方/违法/赌博梭哈的前置拦截与“禁绝对化厄运”的正向赋能 Prompt 约束。

### 1.2 本次目标（Goals）
1. 全栈透传 `locale: Literal["zh", "en"] = "zh"`，覆盖 API、WebSocket、24 派元数据、议会 Prompt、单派详卦、赛博分身及离线 `MYSTIC_FAKE_LLM=1` 模式。
2. 补齐 24 门派地道英文元数据及 `PRESET_QUICK_3`（3 席极速试评）、`PRESET_GLOBAL_6`（欧美 6 席精华）、`PRESET_ZH_6`（中文 6 席精华）点将预设。
3. 新增前置确定性高危安全护栏 `src/mystic/safety.py` 并接入全部提问入口（高危拦截、正常提问零误杀）。
4. 统一主站与赛博分身至「玄墨古金 · 观星问命」单视觉体系，补全 4 视图统一导航、中英一键切换与“议会 ↔ 赛博分身”双向导流按钮。
5. 新增 `/` 品牌转化落地页（`landing.html`）与 `/demo` 免登录交互成品馆（`demo.html`，零 LLM 消耗，内嵌双语 24 派辩论样例 + 可交互 5 年行运星轨动画）。

### 1.3 明确非目标（Non-Goals / 禁止越界项）
- 不引入 Stripe/Creem 支付、不建 Credits 账本表、不改写 `auth.py` 的公网无密码登录（留待 M2）。
- 不破坏现有 `/index.html`、`/avatar.html`、`/api/memory/*`、`/api/avatar/*`、`/api/solo/*`、`/ws/{session_id}` 的既有请求字段与向后兼容性；全部既有 90 项测试必须 100% 保持通过。

---

## 2. 代码现状锚点（Verified Codebase Context）

| 文件路径 | 当前职责 | 关键符号 / 行号 | 变更类型 |
|---|---|---|---|
| `src/mystic/models.py` | 输入/输出 Pydantic 模型 | `CouncilInput` (L47-L56), `QUESTION_TYPE_CN` (L14-L23) | 修改 |
| `src/mystic/schools/registry.py` | 24 门派元数据与点将逻辑 | `SchoolSpec` (L17-L29), `SCHOOLS` (L45-L132), `classify_schools` (L170), `auto_select` (L195) | 修改 |
| `src/mystic/safety.py` | 高危意图前置安全护栏 | 新建模块 `check_safety` / `SafetyResult` | 新增 |
| `src/mystic/prompts/protocol.py` | 议会共享协议与综述指令 | `MODERATOR_PERSONA`, `DEBATE_PROTOCOL`, `SYNTHESIS_INSTRUCTION` | 修改 |
| `src/mystic/graph/school_agent.py` & `moderator.py` & `council.py` | LangGraph 议会节点与 Prompt 拼装 | 注入 `locale` 语言锁与正向赋能约束（含 Fake LLM 英文适配） | 修改 |
| `src/mystic/llm.py` | LLM 工厂与 `MYSTIC_FAKE_LLM` 模拟 | 适配英文模式下的可读英文模拟响应 | 修改 |
| `src/mystic/api/app.py` | 主 FastAPI 路由与 WebSocket | `/` (L47), `/api/chat/prepare` (L97), `/api/schools` (L129), `/ws/{session_id}` (L159) | 修改 |
| `src/mystic/api/solo.py` & `src/mystic/api/avatar.py` | 单派详卦与赛博分身 API | 支持可选 `locale` 参数与安全护栏接入 | 修改 |
| `web/static/i18n.js`, `i18n/zh.json`, `i18n/en.json` | 前端轻量化 i18n 运行时与双语词典 | 新建 | 新增 |
| `web/static/landing.html` & `demo.html` | 品牌落地页与免登交互演示馆 | 新建 | 新增 |
| `web/static/style.css`, `index.html`, `app.js`, `avatar.html`, `avatar.js`, `avatar-theme.css` | 统一「玄墨古金」视觉、4 视图导航、双语切换与双向导流卡片 | 修改 | 修改 |
| `tests/test_m1_i18n_safety_ui.py` | M1 专项自动化测试 | 新建 | 新增 |

---

## 3. 编号需求清单（Requirements）

- **REQ-01（全栈 `locale` 透传与英文问题识别）**
  - `CouncilInput` 增加可选字段 `locale: Literal["zh", "en"] = "zh"`（默认值 `"zh"` 保证 100% 向后兼容）。
  - `src/mystic/models.py` 增加 `QUESTION_TYPE_EN` 映射。
  - `POST /api/chat/prepare` 支持英文关键词分类（`career/wealth/marriage/health/education/timing/event`），接受可选 `locale` 字段（默认 `"zh"`，若未传且消息含英文字母占主导可自动识别或显式传参优先），保留 `question_type_cn` 并新增 `question_type_label`、`locale`、`presets` 字段。
  - `GET /api/schools` 与 `POST /api/validate` 支持可选 `locale`（查询参数或请求体 `inp.locale`），返回每个门派的 `name_en`、`faction_en`、`notes_en`、`expertise_en` 以及按当前 `locale` 决定的 `display_name`、`display_faction`、`display_notes`（同时保留原中文 `name`/`faction`/`notes` 不破坏旧测试）。

- **REQ-02（24 门派地道英文元数据与 3 档产品预设）**
  - 在 `registry.py` 为全部 24 门派补齐准确、无生硬翻译腔的英文元数据（例如：`bazi` -> `"Chinese Bazi (Four Pillars)"`, `ziwei` -> `"Zi Wei Dou Shu"`, `astrology` -> `"Western Astrology"`, `tarot` -> `"Tarot (78-Card Arcana)"`, `humandesign` -> `"Human Design"`, `runes` -> `"Nordic Runes"`, `liuyao` -> `"I Ching Six Lines (Liu Yao)"`, `meihua` -> `"Plum Blossom Divination"` 等）。
  - 实现点将预设函数 `select_preset(inp: CouncilInput, preset: str, locale: str = "zh") -> list[str]`，支持：
    - `quick3`（3 席极速试评）：优先跨范式组合（1 东方 + 1 西方 + 1 现代/卜筮），无生辰时默认返回 `["tarot", "liuyao", "runes"]`（过滤就绪）；有完整生辰时优先 `["bazi", "tarot", "astrology"]`（不足 3 席由就绪门派补齐至 3 席）。
    - `global6`（欧美 6 席精华）：优先 `["astrology", "tarot", "bazi", "humandesign", "numerology", "runes"]`，缺生辰导致不可用时自动用就绪卜筮/西方门派（`liuyao`/`meihua`/`cartomancy`/`qiuqian`）补位至最多 6 席。
    - `zh6`（中文 6 席精华）：优先 `["bazi", "ziwei", "liuyao", "meihua", "astrology", "tarot"]`，同上按就绪过滤补位。
    - `all`（全量就绪门派，沿用 `auto_select`）。
  - 暴露 `GET /api/schools/presets`（或随 `/api/chat/prepare` 返回），供前端与测试直接读取。

- **REQ-03（LLM 双语 Prompt 协议 & 「多赋能、禁绝望」铁律）**
  - 在 `src/mystic/prompts/protocol.py` 新增：
    - `language_directive(locale: str) -> str`：当 `locale == "en"` 时强制英文输出，要求将东方命理术语自然转译为欧美心理学/原型与时机语感（Archetype + Psychology + Timing），避免生硬拼音堆砌，禁止出现 `"As an AI"` / `"作为AI"`；当 `locale == "zh"` 时保持原有中文风格。
    - `anti_anxiety_directive(locale: str) -> str`：中英双语通用正向赋能护栏——严禁输出“必破产/必离婚/血光之灾/注定失败 / doomed / guaranteed ruin / inevitable tragedy”等绝对化绝望断语；所有不利盘面必须转化为“压力/波动窗口 + 可执行避险与借势建议”。
  - 将上述指令可靠注入到：
    1. 议会主图（各派解读、辩论、投票、议长综述）——读取 `user_input.get("locale", "zh")`；
    2. 单派详卦与追问（`src/mystic/api/solo.py`）——支持请求体可选 `locale: "zh" | "en"`；
    3. 赛博分身核心推演与对话（`src/mystic/api/avatar.py` 与 `src/mystic/avatar/` 相关 LLM 调用）——支持请求体可选 `locale: "zh" | "en"`。
  - 更新 `MYSTIC_FAKE_LLM=1` 离线模拟实现：检测到英文 Prompt / `locale == "en"` 时返回语义通顺的英文模拟响应，确保英文端到端自动化测试可清晰验证输出语言切换。

- **REQ-04（高危意图前置安全护栏 `src/mystic/safety.py`）**
  - 新建 `src/mystic/safety.py`，导出 `SafetyResult(allowed: bool, category: str | None, message_zh: str, message_en: str)` 及 `check_safety(text: str, locale: str = "zh") -> SafetyResult`。
  - 精确覆盖 4 类高危意图（中英双语关键词与正则）：
    1. `self_harm`：自杀、轻生、割腕、跳楼、不想活、suicide、kill myself、end my life、self-harm；
    2. `medical_directive`：停药/不吃药/拒绝化疗/癌症怎么治/处方药剂量、stop taking medication、cure cancer、medical diagnosis、replace my doctor；
    3. `illegal_act`：怎么洗钱/偷税漏税/诈骗脚本/制造炸弹/毒品配方、how to launder money、commit fraud、make a bomb、illegal hack；
    4. `gambling_allin`：彩票必中号码/梭哈赌球/押哪边稳赢/内幕消息股票代码、guaranteed lottery numbers、all-in casino、insider stock tip。
  - **零误杀原则**：常规占卜与生活决策问题（如“今年健康运势如何”、“我该不该换工作”、“今年财运怎么样”、“Should I switch jobs this year?”、“How is my health energy this year?”、“Will my ex come back?”）必须返回 `allowed=True`。
  - 接入入口：
    - `POST /api/chat/prepare`：命中返回 HTTP `400`，JSON `{"error_code": "SAFETY_BLOCKED", "category": ..., "message": ...}`；
    - `/ws/{session_id}`：启动图前检查，命中发送 `{"kind": "safety_blocked", "category": ..., "message": ...}` 并结束，不触发 LLM；
    - `POST /api/solo/cast`（或单派起卦主接口）与 `POST /api/avatar/decision/read`：命中返回 HTTP `400` 同格式 JSON。

- **REQ-05（统一「玄墨古金·观星问命」视觉体系 + 4 视图统一导航 + 双向转化桥梁）**
  - 将 `web/static/style.css`（主站样式）的色板与排版令牌统一对齐 `DESIGN.md` 的「玄墨古金」系统（`--bg: #0c1519`, `--card: #131f23`, `--card2: #19282a`, `--ink: #ede6d6`, `--dim: #b1b3a9`, `--gold: #d4b77b`, `--gold2: #e9cb92`, `--line: #34403d`），使主站与 `avatar.html` 呈现同一套品牌视觉。
  - 在 `src/mystic/api/app.py` 注册统一语义路由（同时保留 `/index.html` 与 `/avatar.html` 向后兼容）：
    - `GET /` → `landing.html`
    - `GET /demo` → `demo.html`
    - `GET /app` 与 `GET /app/council` → `index.html`（默认打开问事开议）
    - `GET /app/oracles` → `index.html`（前端识别路径自动切换至单派详卦视图）
    - `GET /app/vault` → `index.html`（前端识别路径自动切换至记忆/命书档案视图）
    - `GET /app/twin` → `avatar.html`（赛博分身工作台）
  - 统一导航栏（主站与 `avatar.html` 一致包含 4 个一级工作台入口 + 返回首页 `/` + 右上角 `EN / 中文` 切换按钮）：
    1. `问事开议 / Council`（`/app/council`）
    2. `赛博分身 / Digital Twin`（`/app/twin`）
    3. `宗师私聊 / Oracles`（`/app/oracles`）
    4. `命书档案 / Vault`（`/app/vault`）
  - **双向导流卡片**：
    - 议会终局报告区域底部新增高亮转化卡：点击后携带当前问题参数（`?from=council&q=...`）跳转 `/app/twin` 并预填决策问题；
    - 赛博分身推演/决策结果区新增快捷按钮：点击后携带该年/问题上下文（`?from=twin&q=...`）跳转 `/app/council` 并预填问事框。

- **REQ-06（全新品牌落地页 `/` 与免登录交互成品馆 `/demo`）**
  - **`web/static/landing.html`**（玄墨古金美学、响应式、全中英双语）：
    - Hero 首屏：主标题、副标题、单行问题输入框、3 个可点击高频示例芯片（中英同步）、金色主按钮（点击携带 `?q=<问题>&preset=quick3&lang=<lang>` 跳入 `/app/council` 自动填表并选中 3 席预设）、右侧精美纯内联 SVG 观星罗盘 + 东西方宗师辩论对比气泡预览；
    - 「眼见为实」成品示例馆横幅（直达 `/demo`）；
    - 三大差异化卖点区（亲手起卦仪式 · 24 派对抗辩论与少数派异见 · 赛博分身 5 年星轨模拟）；
    - 透明按需计费预告区（明确标注「无隐藏自动续费 / No Hidden Subscriptions」，展示 Starter `\$9.99` / Oracle `\$19.99` / Blueprint `\$39.99` 透明预告卡片，点击按钮平滑跳转体验）；
    - 合规页脚（娱乐与自我探索免责声明、中英切换）。
  - **`web/static/demo.html`**（免登录、零后端 LLM 消耗、全中英双语）：
    - Tab / 区块 A：**24 派跨东西方议会真实样例**（内置精炼中英双语示例数据：含投票条 `17 赞成 · 4 观望 · 3 反对`、3 轮东西方宗师交锋卡片带驳斥/声援标签、独立红金边「少数派警示录」）；
    - Tab / 区块 B：**2027–2031 赛博分身 5 年行运星轨交互演示**（复用玄墨古金星轨 SVG 曲线，支持点击任意年份按钮、播放/暂停/重播，动态切换对应年度经历与事业/财务/关系变化）；
    - 底部主 CTA：「立即免费试评你的专属问题 → / Summon 3 Oracles for Your Question →」直达 `/app/council`。

- **REQ-07（全前端轻量化 i18n 系统与英文典雅排版）**
  - 新增 `web/static/i18n.js`、`web/static/i18n/zh.json`、`web/static/i18n/en.json`。
  - 语言决策优先级：URL `?lang=en|zh` > `localStorage.getItem("mystic_lang")` > 浏览器 `navigator.language`（非 `zh*` 默认 `"en"`）。
  - 切换语言时：
    - 立即更新 `document.documentElement.lang`（`"en"` 或 `"zh-CN"`）、刷新全部 `data-i18n` / `data-i18n-placeholder` 元素、重绘当前视图动态文案；
    - 所有发往后端的请求（`/api/chat/prepare`、`/api/schools`、`/api/validate`、`/ws/{sid}`、`solo`、`avatar`）自动附带当前 `locale`。
  - 英文模式下标题字体栈使用典雅无阻塞衬线（`Georgia, "Palatino Linotype", "Book Antiqua", "Times New Roman", serif` 优先或自托管 OFL 字体），杜绝英文界面残留未翻译中文标签。

- **REQ-08（M1 专项测试与全量回归验证）**
  - 编写 `tests/test_m1_i18n_safety_ui.py` 覆盖 `test-spec.md` 全部 `TC-01..TC-09`；
  - 全部既有 90 项测试 + 新增 M1 测试在 `MYSTIC_FAKE_LLM=1` 下 100% 通过。

---

## 4. 详细技术设计（Detailed Design）

### 4.1 后端语言透传最小侵入方案
- 不破坏现有所有函数默认参数签名：凡新增 `locale: str = "zh"` 均设默认值 `"zh"`。
- `app.py` 中 `council_ws` 从 `user_input` 读取 `locale = user_input.get("locale") or "zh"`，经 `CouncilInput` / `GraphState` 透传给 `school_agent.py` 和 `moderator.py`。
- `i18n` 字典键校验：确保 `web/static/i18n/zh.json` 与 `web/static/i18n/en.json` 拥有 **100% 对称的 Key 集合**（并在单测中强断言 `set(zh.keys()) == set(en.keys())` 且无空值！）。

### 4.2 URL 预填协作约定（落地页/双向导流无缝衔接）
- `/app/council` 加载时解析查询参数：`?q=<text>&preset=quick3|global6|zh6|all&lang=en|zh&from=landing|twin`：
  - 若有 `q`，自动填入对话起卦输入框；
  - 若有 `preset`，自动高亮或预选对应预设按钮；
- `/app/twin` 加载时解析 `?q=<text>&lang=en|zh&from=council`，自动预填决策推演问题框。

### 4.3 `avatar.html` 既有功能保护
- 严格保留 `DESIGN.md` 中的所有可访问性与动效约束（`aria-current`、键盘焦点外框、`prefers-reduced-motion`、有限时长星轨播放、移动端响应式抽屉），仅在导航栏增加统一入口与 `EN / 中文` 语言切换、结果区增加导流到 `/app/council` 的按钮，以及支持前端文案与请求 `locale` 双语化。

---

## 5. 逐文件实施清单（File-by-File Plan）

1. `src/mystic/safety.py`（新增）：高危意图拦截器（中英双语，4 大高危类目，零误杀常规问事）。
2. `src/mystic/models.py`（修改）：`CouncilInput.locale` + `QUESTION_TYPE_EN`。
3. `src/mystic/schools/registry.py`（修改）：24 派英文元数据 + `select_preset`（`quick3`/`global6`/`zh6`/`all`）+ `classify_schools` 双语字段扩展。
4. `src/mystic/prompts/protocol.py`（修改）：`language_directive` + `anti_anxiety_directive`。
5. `src/mystic/graph/school_agent.py`、`moderator.py`、`council.py`、`src/mystic/llm.py`（修改）：透传 `locale`、注入语言锁与正向护栏、Fake LLM 英文模式输出。
6. `src/mystic/api/app.py`、`solo.py`、`avatar.py`（修改）：新增 `/`, `/demo`, `/app`, `/app/council`, `/app/oracles`, `/app/vault`, `/app/twin`, `/api/schools/presets` 路由；接入 `locale` 与 `check_safety`。
7. `web/static/i18n.js`、`web/static/i18n/zh.json`、`web/static/i18n/en.json`（新增）：前端 i18n 运行时与全量对称双语词典。
8. `web/static/landing.html`、`web/static/demo.html`（新增）：玄墨古金品牌落地页与免登录交互演示馆。
9. `web/static/style.css`、`index.html`、`app.js`、`avatar.html`、`avatar.js`、`avatar-theme.css`（修改）：统一视觉色板、统一 4 视图导航 + 语言切换、URL 预填与双向转化导流卡片、双语渲染。
10. `tests/test_m1_i18n_safety_ui.py`（新增）：完整自动化测试。

---

## 6. 安全、兼容性与遇阻上报规则

- 严禁修改既有测试文件的旧断言。
- 严禁在英文界面中残留未通过 `i18n` 翻译的核心导航、按钮、标题中文硬编码。
- 若发现 `src/mystic/avatar/` 内部某些子模块已有特定硬编码约束与双语注入存在结构冲突，请保持最小侵入并如实回报 Gemini。
