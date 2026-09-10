# Python 排盘库可用性评估（2026-09 实测）

> 调研代理经 PyPI JSON API / GitHub API 实测确认。同名陷阱包已排除。

## 本项目采用的库（已在 venv 安装并验证）

| 门派 | 库 | 版本 | 状态 | 用途说明 |
|---|---|---|---|---|
| 历法底座 | **lunar_python** | 最新 | 654★ 零依赖 | 公农历互转、干支、节气、八字四柱大运、时辰、神煞 |
| 紫微斗数 | **iztro-py** | 最新 | 纯Python移植 | by_solar/by_lunar 排盘；**语言参数有bug需自做i18n映射**（词典在 iztro_py.i18n.locales.zh_CN.translations，嵌套结构） |
| 奇门遁甲 | **kinqimen** | 最新 | 143★ 活跃 | 时家/刻家/日家奇门排局 |
| 大六壬 | **kinliuren** | 最新 | 103★ 活跃 | 三传四课天地盘天将神煞；需自配干支历（用lunar_python） |
| 太乙神数 | **kintaiyi** | 最新 | 56★ 活跃 | 年月日时分计+命法 |
| 西方占星 | **kerykeion** | 5.x 活跃 | AGPL | 本命盘/流年/SVG；离线传 lat/lon 即可 |
| 天文底座 | **pyswisseph** | 2.10 | AGPL | 吠陀（恒星黄道+Lahiri）与人类图（双盘64门）自研底座 |
| 玛雅历 | **convertdate** | 2.4.1 | 维护中 | 传统制 Tzolkin/Haab/LongCount |

## 安装失败/降级记录

- **py-iztro**（pythonmonkey 直跑 JS iztro）：Windows 构建 pminit 失败 ❌ → **走 iztro-py 兜底成功** ✅
- 若 iztro-py 也不可用，最后兜底：Node v22 已装，`npm install iztro` 子进程调用（iztro 母库 4144★ 是事实标准）

## 自建数据集的体系（无可用库）

| 体系 | 数据 | 规模 |
|---|---|---|
| 塔罗 | 78牌（22大阿+56小阿，正逆位关键词） | 自建 JSON，RWS 牌义公有领域 |
| 卢恩符文 | 24+1符文名义 | 自建 |
| 欧甘树文 | 25符文 | 自建 |
| 扑克占卜 | 52牌义（按花色主题×数字义生成） | 自建 |
| 观音灵签 | 100签（签诗+解曰） | 自建，v1 先收录可靠子集并标注数据版本 |
| 称骨算命 | 年60/月12/日30/时12骨重表+称骨歌52档 | 自建（经典查表） |
| 姓名五格 | 康熙笔画字典（常用名用字）+81数理 | 自建，缺字回退简体笔画并标注警告 |

## ⚠️ PyPI 同名陷阱（已核实排除）

- `runes` = Macaroons cookie 令牌库，非卢恩占卜
- `tzolkin` = 调度排程库，非玛雅历
- `mayan` / `human-design` / `birthchart` / `iztro`(Python) → PyPI 404 不存在
- `tarot`（0.0.4）多年未更新仅三牌阵 → 不用，自建
- `gematria`（0.0.1）空壳不可用

## 未采用但记录在案的库

- **lunar-python 升级版 tyme**（6tail 出品，含藏历/月相）
- **sxtwl**（寿星天文历，C++扩展，公元前722~9999年超长时域）——需要超长历史时用
- **china-testing/bazi**（1510★，三命通会断语库）
- **ichingshifa**（284★，大衍筮法+纳甲装卦）——本项目六爻自研装卦（仪式交互可控性优先），用它交叉验证
- **PyJHora**（JHora移植，吠陀功能全）——API 质量 uncertain，吠陀核心自研
- **life-chart-engine**（人类图，需 Python 3.12）——本机 3.11 不满足，人类图自研
- **babyname/fate**（2408★ Go 起名引擎）——五格/诗词规则可借鉴
- AGPL 许可（kerykeion/pyswisseph）：开源/个人使用无碍，商用需评估
