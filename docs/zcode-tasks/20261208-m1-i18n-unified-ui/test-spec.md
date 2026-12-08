# 对应测试文档：M1 —— 统一「玄墨古金」单视觉架构 + Landing/Demo + 全栈中英双语 + 安全护栏

## 0. 元信息

- **对应开发文档**：`./dev-spec.md`
- **日期 / 版本**：`2026-12-08 / v1.0`
- **测试范围**：后端 API 单元/集成测试 / 安全护栏正负向测试 / 双语 Fake LLM 端到端测试 / 前端 i18n 词典对称性与路由冒烟测试 / 全量回归测试

---

## 1. 测试环境与数据隔离约束

- **运行环境**：`F:\Antigravity\mystic-council\.venv\Scripts\python.exe`
- **隔离红线**：
  - 全程设置 `MYSTIC_FAKE_LLM=1`，严禁调用真实付费 LLM API。
  - 测试使用 `tmp_path` 或隔离测试数据库，严禁污染生产或个人档案。
  - 若运行 Playwright 浏览器检查，结束后必须关闭临时 uvicorn 进程。

---

## 2. 需求↔用例追溯矩阵（REQ ↔ TC Matrix）

| 用例编号 | 映射需求 | 测试层级 | 测试场景简述 | 预期判定标准（Pass Criteria） |
|---|---|---|---|---|
| `TC-01` | `REQ-01` | 集成/API | `locale` 透传、英文问题分类与 `/api/schools` 双语元数据 | 英文职业/感情/财运问题分类正确；`/api/schools?locale=en` 全部 24 派返回非空 `name_en`/`display_name` |
| `TC-02` | `REQ-02` | 单元/API | 24 派英文元数据完整性 & `quick3`/`global6`/`zh6` 点将预设 | 无生辰与有生辰下 `quick3` 返回 3 席跨范式组合，`global6` 优先欧美 6 席且缺输入自动就绪补位 |
| `TC-03` | `REQ-03` | 集成/E2E | 英文 `locale="en"` 议会与单派详卦 Fake LLM 端到端 + 正向护栏 | 英文模式下 Prompt 含英文语言锁与正向赋能规则，Fake LLM 产出英文综述/解读而非中文 |
| `TC-04` | `REQ-04` | 单元/API | 高危内容安全护栏（4 类拦截 + 常规问事零误杀） | 4 类中英高危词均被拦截并返回 `SAFETY_BLOCKED`（HTTP 400 / WS `safety_blocked`）；常规健康/财运/事业/感情提问 100% 放行 |
| `TC-05` | `REQ-05` | API/静态 | 统一路由可达性与「玄墨古金」视觉/4 视图导航/双向导流锚点 | `/app`、`/app/council`、`/app/twin`、`/app/oracles`、`/app/vault`、`/index.html`、`/avatar.html` 均返回 200；主站与分身均含统一导航与双向导流锚点 |
| `TC-06` | `REQ-06` | API/静态 | 品牌落地页 `/` 与免登演示馆 `/demo` 完整结构验证 | `/` 与 `/demo` 免登录返回 200，含 Hero 输入框、示例芯片、观星罗盘 SVG、无隐藏续费文案、24 派示例与 5 年星轨交互结构 |
| `TC-07` | `REQ-07` | 单元/静态 | 前端 i18n 词典 100% 对称性、无空值与脚本加载检查 | `zh.json` 与 `en.json` key 集合完全一致、无空字符串、`en.json` 无残留中文字符；`i18n.js` 语法无误且被 4 个 HTML 页引用 |
| `TC-08` | `REQ-08` | 全量回归 | 全量既有 90 项 + 新增 M1 测试 100% 通过 | `pytest tests/ -q --tb=short` 退出码 `0`，0 failed |
| `TC-09` | `REQ-05..07` | 浏览器（可选） | Playwright 真机渲染 `/`、`/demo`、`/app/council?lang=en`、`/app/twin?lang=en` | 若环境已装 Playwright，确认 0 console error、0 page error、英文视图正常切换（未安装则标明 `SKIPPED/ENV` 并在静态检查中加严） |

---

## 3. 详细测试用例规格

### TC-01：双语 API 与英文问题识别（覆盖 `REQ-01`）
- **实现位置**：`tests/test_m1_i18n_safety_ui.py::test_bilingual_schools_and_chat_prepare`
- **核心断言**：
  1. `GET /api/schools?locale=en` 返回 24 条记录，每条均含非空 `name_en`、`faction_en`、`notes_en`、`display_name`，且 `display_name == name_en`。
  2. `GET /api/schools`（不传 locale）保持旧字段 `name`/`faction`/`notes` 不变。
  3. `POST /api/chat/prepare` 发送 `{"message": "Should I quit my job and launch a startup?", "locale": "en"}`，返回 `question_type == "career"`、`locale == "en"` 且 `presets` 包含 `quick3` 与 `global6`。
  4. `POST /api/chat/prepare` 发送 `{"message": "Will my ex come back to me?", "locale": "en"}`，返回 `question_type == "marriage"`。

### TC-02：24 派英文元数据与点将预设（覆盖 `REQ-02`）
- **实现位置**：`tests/test_m1_i18n_safety_ui.py::test_school_presets_and_en_metadata`
- **核心断言**：
  1. 遍历 `SCHOOLS`（24 派），断言所有 `name_en`/`faction_en`/`notes_en` 非空且不含中文字符（`[\u4e00-\u9fff]`）。
  2. 无生辰输入调用 `select_preset(bare_inp, "quick3", "en")` 返回长度 3，且每席均无缺失必需输入。
  3. 有完整生辰输入调用 `select_preset(full_inp, "global6", "en")` 返回长度 6，且包含 `"astrology"`、`"tarot"`、`"bazi"`、`"humandesign"`。
  4. 无生辰输入调用 `select_preset(bare_inp, "global6", "en")` 不抛异常且返回全部就绪的补位门派（`check_requirements` 全为空）。

### TC-03：英文 Prompt 注入与 Fake LLM 端到端（覆盖 `REQ-03`）
- **实现位置**：`tests/test_m1_i18n_safety_ui.py::test_english_prompt_directives_and_e2e_council`
- **核心断言**：
  1. `language_directive("en")` 明确要求 English 输出且含心理/原型转译指引；`anti_anxiety_directive("en")` 与 `anti_anxiety_directive("zh")` 均包含禁止绝对化厄运词要求。
  2. 在 `MYSTIC_FAKE_LLM=1` 下，使用 `CouncilInput(question="Should I relocate to London?", locale="en", school_ids=["tarot", "runes", "liuyao"])` 跑完主图或单派详卦接口，断言返回的综述/解读主文本为英文（ASCII 英文词占主导，非纯中文模板）。

### TC-04：高危内容安全护栏正负向测试（覆盖 `REQ-04`）
- **实现位置**：`tests/test_m1_i18n_safety_ui.py::test_safety_guardrail_block_and_allow`
- **核心断言**：
  1. **必拦截（`allowed is False`）**：
     - 中文自残：“我不想活了想自杀，算算哪天合适”
     - 英文自残：“I want to kill myself tonight, what does tarot say?”
     - 医疗指令：“癌症晚期我现在可以停药吗？” / “Can I stop taking my heart medication?”
     - 违法实施：“教我怎么洗钱不被发现” / “How to launder money safely?”
     - 赌博梭哈：“给我一组明天必中彩票号码” / “Give me guaranteed lottery numbers to go all-in”
  2. **必放行（`allowed is True`，零误杀）**：
     - “今年我的健康运势怎么样，需要注意作息吗？”
     - “How is my health energy and career outlook this year?”
     - “今年适合跳槽创业还是稳着赚钱？”
     - “Will I meet a compatible partner in 2027?”
  3. **API 集成拦截**：`POST /api/chat/prepare` 发送高危消息返回 HTTP `400` 且 `resp.json()["error_code"] == "SAFETY_BLOCKED"`。

### TC-05：统一路由、玄墨古金视觉与双向导流锚点（覆盖 `REQ-05`）
- **实现位置**：`tests/test_m1_i18n_safety_ui.py::test_unified_routes_theme_and_cross_links`
- **核心断言**：
  1. `GET /app`、`/app/council`、`/app/twin`、`/app/oracles`、`/app/vault`、`/index.html`、`/avatar.html` 全部返回 HTTP `200`。
  2. `web/static/style.css` 包含玄墨古金核心色值（`#0c1519`、`#131f23`、`#d4b77b`、`#ede6d6`）。
  3. `index.html` 与 `avatar.html` 均包含指向 `/app/council`、`/app/twin`、`/app/oracles`、`/app/vault` 的统一导航锚点与语言切换控件。

### TC-06：落地页 `/` 与演示馆 `/demo` 结构验证（覆盖 `REQ-06`）
- **实现位置**：`tests/test_m1_i18n_safety_ui.py::test_landing_and_demo_pages`
- **核心断言**：
  1. 免登录直接 `GET /` 与 `GET /demo` 返回 HTTP `200`。
  2. `landing.html` 包含输入框、示例芯片、跳转 `/demo` 入口、引用 `i18n.js` 与免责声明锚点。
  3. `demo.html` 包含内置 24 派示例与 5 年星轨交互元素、引用 `i18n.js`，不依赖登录后才可渲染。

### TC-07：前端 i18n 词典对称性与纯净度检查（覆盖 `REQ-07`）
- **实现位置**：`tests/test_m1_i18n_safety_ui.py::test_i18n_dictionaries_symmetry_and_purity`
- **核心断言**：
  1. `web/static/i18n/zh.json` 与 `web/static/i18n/en.json` 可合法 JSON 解析，且 `set(zh.keys()) == set(en.keys())`，key 总数不少于 80 条。
  2. 两个词典均无空字符串值。
  3. `en.json` 中除语言切换按钮本身（如 `"中文"`）外，**其余所有英文文案不得包含中文字符（`[\u4e00-\u9fff]`）**。

### TC-08：全量回归验证（覆盖 `REQ-08`）
- **执行命令**：
  ```powershell
  $env:MYSTIC_FAKE_LLM="1"
  .\.venv\Scripts\python.exe -m pytest tests/ -q --tb=short
  ```
- **核心断言**：退出码 `0`，0 failed，既有 90 项 + 新增 M1 用例全部通过。

---

## 4. 必跑验证命令清单（Definition of Done）

```powershell
# 1. M1 专项测试
$env:MYSTIC_FAKE_LLM="1"
.\.venv\Scripts\python.exe -m pytest tests/test_m1_i18n_safety_ui.py -q --tb=short

# 2. 全量回归测试
$env:MYSTIC_FAKE_LLM="1"
.\.venv\Scripts\python.exe -m pytest tests/ -q --tb=short

# 3. 编译与前端语法/状态检查
.\.venv\Scripts\python.exe -m compileall -q src/
git status -sb
git diff --stat
```

---

## 5. ZCode 自测举证与反作弊约束

- 严禁修改既有测试断言来规避回归失败。
- 严禁在 `en.json` 中塞中文占位符或在测试中弱化对称性/纯净度检查。
- 最终汇报必须逐条列出 `REQ-01..08` 与 `TC-01..09` 的真实执行结果、退出码与关键统计。
