<h1 align="center">☯ 玄学议会 Mystic Council</h1>

<p align="center">
命理玄学多智能体对抗系统 · 24 门派议会 · 赛博分身决策树
</p>

<p align="center">
简体中文 | <a href="README.en.md">English</a>
</p>

<p align="center">
  <img alt="license" src="https://img.shields.io/badge/license-MIT-3f6b4f.svg">
  <img alt="python" src="https://img.shields.io/badge/python-3.10%2B-1c4a42.svg">
  <img alt="tests" src="https://img.shields.io/badge/tests-70%20passed-3f6b4f.svg">
  <a href="https://github.com/redmaplewww/mystic-council/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/redmaplewww/mystic-council/actions/workflows/ci.yml/badge.svg"></a>
</p>

> 古今中外 24 个算命门派同堂议事：独立起盘推演 → 当庭对抗辩论 → 投票表决 → 专家团意见综述（少数派异见完整保留）。
>
> **赛博分身**：五层用户画像 → 一致性校准（含历史回测）→ 决策树推演（先算命、再指定选择、递归分叉出人生树）。

![报告页预览](docs/img/report-preview.png)

**[👉 查看真实运行示例：24 派完整报告](examples/report-24schools.html)**（单文件 HTML，可直接下载打开；更多见 [examples/](examples/)）

基于 **LangGraph 1.2** 构建。每个门派 = 一个 Agent（确定性排盘引擎 + LLM 宗师解读双层架构），随机起卦全程可审计（seed 留档可复现），辩论全程 checkpoint 留档可回放。

## Web 前端（主站四视图 + 独立赛博分身页）

启动服务后打开 `http://127.0.0.1:8420`（首次使用先注册账号）：

- **💬 对话起卦**：聊天框直接问事 → 自动识别题型 → 一键开议（推荐阵容）/ 快卦（无需生辰）/ 补录档案 / 去点将台自选；终局出报告摘要+完整报告入口
- **🏛️ 议会大厅**：完整表单 → 三档点将台 → 辩论直播（立场榜/驳斥标记）→ 终局报告
- **📿 单派详卦**：任选宗师单独起卦详解（分节详文+原始盘面 JSON），**可继续追问**（同局对话有记忆）
- **🧠 记忆**：生辰档案（对话起卦自动复用）+ 全部议会/详卦历史

**🤖 赛博分身（独立页面 `avatar.html`）**：三步建分身（生辰与身份 → 性格快测 → 存量挖掘+命理层）→ 关键决策算命 / 全景人生 → 人生轨迹（树状图/时间线）→ 验证分身（对话/一致性校准）→ 历史。视觉采用「命盘制图」主题（冷白格纸、松墨绿线条、楷体标题、朱印点睛），每个功能块都有引导文案。

![赛博分身页面](docs/img/avatar-page.png)

仪式交互：六爻铜钱摇卦×6、塔罗 78 牌亲选、梅花报数、测字写字、摇签筒——议会中经 interrupt 弹窗，详卦中为内嵌组件，均可重做。

## 账号系统

- **注册 / 登录 / 登出**：PBKDF2-SHA256（20 万轮 + 随机盐），HttpOnly Cookie（30 天）；接口同时支持 `Authorization: Bearer <token>`
- **数据隔离**：生辰档案、议会/详卦历史、画像、访谈、校准、对话、推演与决策树记录全部按 `user_id` 归属；WebSocket 与报告回放也校验归属
- **首个注册账号**自动继承本机旧的单用户（`local`）数据；未登录访问业务接口返回 401，前端自动弹出登录框
- 接口：`POST /api/auth/register | login | logout`、`GET /api/auth/me`

## 环境要求

- Python 3.10+（**推荐 3.11**；3.12 下 `pyswisseph` 需源码编译，且建议安装后补 `pip install "ephem>=4.2"`）
- Windows / Linux / macOS，无需 GPU
- 可选 Node 22（iztro 兜底，非必需）
- **奇门遁甲（可选）**：`kinqimen` 钉死 `ephem==4.1.3`（Python 3.11+ 无预编译轮子）。启用：
  ```bash
  pip install "ephem>=4.2" "sxtwl==2.0.6"
  pip install --no-deps "kinqimen==0.0.6.6"
  ```

## 快速开始

```bash
cd mystic-council
python -m venv .venv
.venv\Scripts\pip install -e ".[ziwei-py]"   # Windows；Linux/macOS: .venv/bin/pip
copy .env.example .env                   # 见下方"LLM 配置档案"
.venv\Scripts\python.exe -m uvicorn mystic.api.app:app --port 8420
# 浏览器打开 http://127.0.0.1:8420
```

## LLM 配置档案（configs/llm_profiles.json）

多套 LLM 配置可切换：`MYSTIC_LLM_PROFILE=<名称>` 选择档案，显式环境变量（LLM_API_KEY/LLM_BASE_URL/LLM_MODEL…）优先于档案值。档案含密钥已被 .gitignore 排除。内置档案：`relay-gpt`（GPT 中转站，经实测主力模型 codex-auto-review 中文+function calling 可用）、`deepseek`、`zhipu`。新增厂商只需在 profiles 里加一段。预检：`python scripts/preflight.py`。

不配 API Key 也可运行（离线模拟模式，排盘引擎真实、LLM 部分用假数据，用于体验流程与开发调试）：

```bash
MYSTIC_FAKE_LLM=1 .venv/Scripts/python.exe -m uvicorn mystic.api.app:app --port 8420   # Git Bash
set MYSTIC_FAKE_LLM=1 && .venv\Scripts\python.exe -m mystic.cli --question "test"      # CMD 冒烟
```

CLI 快速跑一场（Git Bash）：

```bash
.venv/Scripts/python.exe -m mystic.cli \
  --question "今年换工作是否可行" --type career \
  --birth 1990-05-21 --time 10:00 --male --place 北京 --name 张伟
```

## 系统架构

```
intake(点将) → rituals(起卦仪式 interrupt×N) → fan_out_readings(Send 并行 24 派)
→ set_agenda(议长提炼议题) → [start_round → fan_out_debate(每派驳斥/坚持/让步) → converge]×R轮
→ fan_out_votes(Send 并行投票) → tally(相似度聚类计票) → synthesize(综述+markdown存档) → END
```

- **Send API** 动态并行分发（一场议会 22 派同时起盘/发言）
- **interrupt + Command(resume)** 实现起卦仪式：六爻铜钱摇卦×6、塔罗 78 牌亲选 5 张、梅花报数、测字写字、摇签
- **reducer 汇合**（readings/debate_log/votes 用 `Annotated[list, add]`）保证并行确定性
- **AsyncSqliteSaver** checkpoint：任一场议会可从任意节点回放（`GET /api/report/{sid}`）
- **收敛判定**：方向一致+置信差小→共识散会；立场无漂移→僵局散会；否则继续（默认 2 轮封顶，可配）
- **投票**：每派逐议题投"真实认可的结论"（可反对多数派），difflib 聚类计票，平票议长裁定并标注

## 赛博分身与决策推演（src/mystic/avatar/）

**用户画像（五层 + 溯源 + 版本）**：事实层（生辰/职业/家庭/人生大事时间线）· 人格层（大五/决策风格/风险偏好/掌控感）· 价值层（八维权重/目标/恐惧/底线）· 风格层（语言风格采样）· 命理层（八字/紫微/吠陀引擎派生人格面 + 与自评的张力点）。每条特质必带 evidence 来源，更新走单一入口、版本自增，全链路 `avatar_events` 可审计。

**构建管线（三档渐进，一套题库）**：存量挖掘（历史卦例/档案/对话自动提炼，零操作）→ 自适应访谈（T1 快速 10 题 / T2 标准 +15 / T3 深度 +23 含回测事件；选择题映射表**确定性**更新，自由文本攒批 LLM 提炼）→ 命理层（确定性引擎，免 LLM）。

**一致性四道防线**：① 证据溯源 ② 校准问答（10 道 held-out 情境题，用户与分身盲答比对：精确 1.0 / 标签重叠 0.5）③ **历史回测**（深度档回填的人生大事盲化结局让分身重演，定向标签确定性比对，总分=问答60%+回测40%）④ 纠错回路（"分身不像我" → LLM 画像补丁建议 → 确认入库升版本）。

**多流派会诊（不再是"一家之言"）**：每节点按「领域擅长打底 + 跨范式补位」选派 2~4 派（命理/卜筮/三式/西方/世界/现代），会诊输出**全域六面裁决**——事业、财运、感情婚姻、健康、人际关系、心性成长，逐面给吉凶、时点与支持门派；盘面未涉及的面向会如实标注「诸派未及此域」，不硬编。流派分歧单独保留（`dissent`），不合稀泥。

**决策树推演（核心）**：用户提出一个真实决策 → 先做多流派会诊 → 生成 2~3 个具体选项 → **用户指定分身选哪条路**（或让分身按人格自选）→ 沿所选路径每 2 年推演一步，未来时刻真实排盘；**会诊判断该阶段出现新决策时自动分叉**，分身继续选择，其余选项各推一步作为对照支线 → 最终输出**树状图**，一眼看清不同选择各自的结局与风险。年限 3~10 年可配，综述 markdown 存档 `archives/avatar/`。

**全景人生**：以**用户自己的画像**为人物底本（不再写死虚构人物），从当前年龄起推演 18 年；节点主题按年龄与家庭状态动态生成（现状/立业/遇合/成家/添丁/置业/分水岭/关口/亲职/中场），与出生盘的八字大运、吠陀大运、行运窗口互相印证。

**轨迹扫描（旧版）**：节点年份来自确定性命理时间轴（八字大运边界 / 吠陀 Vimshottari 切换 / 占星行运半年扫描 / 人生里程碑），分身按所选方向取 N 个节点；节点间携带 `carry_state`，前一个决策会改变后一个节点的语境。

```
GET/POST /api/avatar/profile(/seed|/mystic|/patch)     画像：读取/存量挖掘/命理层/补丁
GET/POST /api/avatar/interview(/next|/answer|/flush)    自适应访谈
POST     /api/avatar/calibrate(/start|/answer|/finish)  一致性校准（问答+回测）
GET/POST /api/avatar/chat(/history) | /correction       分身对话/历史 | 纠错补丁
POST     /api/avatar/direction | /trajectory(/start)    方向选择 | 轨迹扫描（后台+轮询）
POST     /api/avatar/decision/read | /choose            决策树：会诊选项 | 指定选择并展开
POST     /api/avatar/panorama/start                     全景人生（基于用户画像）
GET      /api/avatar/trajectory[/{run_id}]              推演列表 / 状态与时间线
POST     /api/auth/register | login | logout            账号系统
```

## 24 门派席位

| 阵营 | 门派（引擎） |
|---|---|
| 命理派 | 八字(lunar_python) · 紫微(iztro-py) · 称骨(自研查表) · 河洛理数(自研) · 姓名五格(自研康熙库) |
| 三式殿 | 奇门遁甲(kinqimen，可选安装) · 大六壬(kinliuren) · 太乙神数(kintaiyi，宏观大势席位) |
| 卜筮派 | 六爻纳甲(自研装卦，摇卦仪式) · 梅花易数(自研，报数仪式) · 观音灵签(100签真实数据，摇签仪式) · 测字(纯LLM拆字) |
| 风水派 | 八宅(自研游年翻卦) · 玄空飞星(自研下卦排盘) |
| 西方玄学 | 西方占星(kerykeion+行运) · 塔罗(78牌数据集，亲选牌仪式) · 数字命理(自研) · 扑克占卜 · 卢恩符文 |
| 世界流派 | 吠陀占星(pyswisseph恒星黄道+Vimshottari大运) · 九星气学(自研) · 玛雅历(convertdate) · 欧甘树文 |
| 现代综合派 | 人类图(pyswisseph双盘+64门36通道9中心) |

v2 预留席位（registry 即插即用）：七政四余、铁板神数（考刻多轮）、Ifá、面相手相（需视觉模型）、三合/形势派、卡巴拉、时轮历。

## 目录结构

```
src/mystic/
├── engines/      # 24 个确定性排盘引擎（calendar 历法底座 / kentang 三式适配 / oracle 数据集引擎…）
├── schools/      # 门派注册表（元数据/输入要求/仪式定义/就绪检测）
├── graph/        # LangGraph：state / school_agent(解读·辩论·投票节点) / moderator(议程·收敛·计票·综述) / council(主图)
├── avatar/       # 赛博分身：profile(五层画像) / bank(题库) / builder / mystic_layer / interview / calibrate / persona / nodes(骨架) / trajectory(轨迹扫描) / decision_tree(决策树) / panorama(全景人生)
├── prompts/      # 24 派宗师人设 + 辩论协议 + 议长/投票/综述指令
├── api/          # FastAPI + WebSocket 直播 + avatar 分身路由 + auth 账号系统
├── data/         # 塔罗78 / 观音灵签100 / avatar_questions 画像题库
├── llm.py        # OpenAI 兼容 LLM 工厂 + fake 模式 + 并发闸
└── cli.py        # 命令行冒烟
web/static/       # 主站四视图 + 独立赛博分身页（avatar.html / avatar.js / auth.js / avatar-theme.css）
docs/research/    # 立项调研：门派大全 / Python库评估 / LangGraph要点
tests/            # 70 项测试：引擎锚定 + 主图端到端 + 画像/骨架/轨迹/决策树/全景/账号/API
```

## 配置（.env）

| 变量 | 说明 |
|---|---|
| `DEEPSEEK_API_KEY` | 必填（真实模式）；换成其他厂商改 `LLM_BASE_URL`/`LLM_MODEL` 即可 |
| `MYSTIC_MAX_ROUNDS` | 辩论轮数上限（默认 2；一轮≈24派×1次LLM） |
| `MYSTIC_MAX_SCHOOLS` | 单场最多门派数（默认 24） |
| `MYSTIC_MAX_CONCURRENCY` | LLM 并发闸（默认 8，防限流） |
| `MYSTIC_FAKE_LLM` | 1=离线模拟 |
| `MYSTIC_LLM_PROFILE` | 选择 `configs/llm_profiles.json` 中的 LLM 档案 |

成本参考：一场 22 派×2轮 ≈ 130 次 deepseek-chat 调用，约几毛钱~几元人民币。

## 工程说明与已知边界

- **数据版本**：观音灵签为传统流通本全文（公有领域）；称骨歌/康熙笔画/81数理为通行本 v1 数据（README 附注可校对扩充）；玛雅历为传统 Tzolkin（非 Dreamspell）；玄空为下卦法（未含兼向替卦）；河洛理数爻运分段从简并已标注。
- **kentang 三式库**的 `import config` 命名冲突已用"临时置顶 sys.path + 清缓存"隔离；库输出为繁体（原貌保留）。
- **py-iztro** 在 Windows 构建失败 → 已用 iztro-py（纯 Python）；如再不可用可走 Node iztro 子进程兜底（本机 Node 22 已验证）。
- **AGPL 库**（kerykeion/pyswisseph）：个人/开源使用无碍，闭源商用需评估。
- 免责声明：本系统为传统文化研究与娱乐用途，所有结论不构成现实决策依据。

## 测试

```bash
.venv/Scripts/python.exe -m pytest tests/ -q   # 70 项：引擎锚定 + 主图端到端 + 分身全链路 + 账号隔离
```

## 贡献

欢迎提交 issue / PR，开发与提交规范见 [CONTRIBUTING.md](CONTRIBUTING.md)；版本记录见 [CHANGELOG.md](CHANGELOG.md)。
