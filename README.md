# ☯ 玄学议会 Mystic Council

> 命理玄学多智能体对抗系统 —— 古今中外 24 个算命门派同堂议事：独立起盘推演 → 当庭对抗辩论 → 投票表决 → 专家团意见综述（少数派异见完整保留）。

![报告页预览](docs/img/report-preview.png)

**[👉 查看真实运行示例：24 派完整报告](examples/report-24schools.html)**（单文件 HTML，可直接下载打开；更多见 [examples/](examples/)）

基于 **LangGraph 1.2** 构建。每个门派 = 一个 Agent（确定性排盘引擎 + LLM 宗师解读双层架构），随机起卦全程可审计（seed 留档可复现），辩论全程 checkpoint 留档可回放。

## Web 前端（四视图 SPA）

启动服务后打开 `http://127.0.0.1:8420`：

- **💬 对话起卦**：聊天框直接问事 → 自动识别题型 → 一键开议（推荐阵容）/ 快卦（无需生辰）/ 补录档案 / 去点将台自选；议会过程消息在对话中滚动，起卦仪式弹窗亲手操作，终局出报告摘要+完整报告入口
- **🏛️ 议会大厅**：完整表单 → 三档点将台（推荐/可选/未解锁）→ 辩论直播（立场榜/驳斥标记）→ 终局报告
- **📿 单派详卦**：任选一位宗师单独起卦详解（分节详文+原始盘面 JSON），**可继续追问**（同局对话有记忆），结果自动入档
- **🧠 记忆**：生辰档案（对话起卦自动复用）+ 全部议会/详卦历史，点击可回看报告或恢复详卦对话

仪式交互：六爻铜钱摇卦×6、塔罗 78 牌亲选、梅花报数、测字写字、摇签筒——议会中经 interrupt 弹窗，详卦中为内嵌组件，均可重做。

## 快速开始

```bash
cd mystic-council
python -m venv .venv
.venv\Scripts\pip install -e .          # Windows；Linux/macOS: .venv/bin/pip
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

## 24 门派席位

| 阵营 | 门派（引擎） |
|---|---|
| 命理派 | 八字(lunar_python) · 紫微(iztro-py) · 称骨(自研查表) · 河洛理数(自研) · 姓名五格(自研康熙库) |
| 三式殿 | 奇门遁甲(kinqimen) · 大六壬(kinliuren) · 太乙神数(kintaiyi，宏观大势席位) |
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
├── prompts/      # 24 派宗师人设 + 辩论协议 + 议长/投票/综述指令
├── api/          # FastAPI + WebSocket 流式直播
├── data/         # 塔罗78 / 观音灵签100（传统文本）
├── llm.py        # DeepSeek(OpenAI兼容)工厂 + fake 模式 + 并发闸
└── cli.py        # 命令行冒烟
web/static/       # 前端四屏（问事表单/点将台/仪式+辩论直播/终局报告）
docs/research/    # 立项调研：门派大全 / Python库评估 / LangGraph要点
tests/            # 22 项测试：引擎案例锚定 + 主图端到端（fake LLM 无网络依赖）
```

## 配置（.env）

| 变量 | 说明 |
|---|---|
| `DEEPSEEK_API_KEY` | 必填（真实模式）；换成其他厂商改 `LLM_BASE_URL`/`LLM_MODEL` 即可 |
| `MYSTIC_MAX_ROUNDS` | 辩论轮数上限（默认 2；一轮≈24派×1次LLM） |
| `MYSTIC_MAX_SCHOOLS` | 单场最多门派数（默认 24） |
| `MYSTIC_MAX_CONCURRENCY` | LLM 并发闸（默认 8，防限流） |
| `MYSTIC_FAKE_LLM` | 1=离线模拟 |

成本参考：一场 22 派×2轮 ≈ 130 次 deepseek-chat 调用，约几毛钱~几元人民币。

## 工程说明与已知边界

- **数据版本**：观音灵签为传统流通本全文（公有领域）；称骨歌/康熙笔画/81数理为通行本 v1 数据（README 附注可校对扩充）；玛雅历为传统 Tzolkin（非 Dreamspell）；玄空为下卦法（未含兼向替卦）；河洛理数爻运分段从简并已标注。
- **kentang 三式库**的 `import config` 命名冲突已用"临时置顶 sys.path + 清缓存"隔离；库输出为繁体（原貌保留）。
- **py-iztro** 在 Windows 构建失败 → 已用 iztro-py（纯 Python）；如再不可用可走 Node iztro 子进程兜底（本机 Node 22 已验证）。
- **AGPL 库**（kerykeion/pyswisseph）：个人/开源使用无碍，闭源商用需评估。
- 免责声明：本系统为传统文化研究与娱乐用途，所有结论不构成现实决策依据。

## 测试

```bash
.venv/Scripts/python.exe -m pytest tests/ -q   # 22 项：引擎案例锚定 + 主图端到端
```
