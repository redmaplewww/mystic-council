# M0 依赖开源许可证审计报告（Mystic Council）

> **审计时间**：2026-12-08  
> **审计环境**：`F:\Antigravity\mystic-council\.venv`（Python 3.12，`importlib.metadata` 实测全量扫描）

## 一、核心合规结论

- **AGPL / GPL 强传染依赖数量**：**`0`**（原 AGPLv3 依赖 `kerykeion` 与 `pyswisseph` 已彻底从 `pyproject.toml`、源码与运行环境中移除）。
- **核心排盘引擎商用安全性**：
  - 西方占星 / 吠陀占星 / 人类图：`skyfield==1.55`（MIT）+ `jplephem==2.24`（MIT）+ `sgp4==2.27`（MIT）+ NASA JPL `de421.bsp`（公有领域）→ **100% 闭源商用安全**。
  - 八字 / 紫微 / 三式：`lunar_python`（MIT）、`iztro-py`（包内 LICENSE 实为 MIT，元数据未填）、`kinliuren`（MIT）、`kintaiyi`（MIT）、`kinqimen`（MIT）、`sxtwl`（BSD）、`ephem`（MIT）→ **100% 闭源商用安全**。
- **需关注项（非阻塞）**：
  1. **`PyMeeus==0.5.12`（LGPLv3）**：经 `convertdate==2.5.1`（MIT）传递引入，仅用于「玛雅历」席位。作为未修改的标准第三方库在服务端动态调用，LGPLv3 不触发 SaaS 闭源传染义务；如需 100% 零 Copyleft 洁癖，后续可 30 行纯 Python 替换玛雅 Tzolkin 历法并移除 `convertdate`。
  2. **`iztro-py==0.5.0`（元数据 Unknown，实为 MIT）**：仅用于「紫微斗数」席位，已核验实际协议为 MIT。
  3. **`certifi`（MPL-2.0）、`orjson`（MPL-2.0 / Apache-2.0 / MIT）**：弱文件级或双许可，商用完全安全。

## 二、全量已安装包清单（实测）

| 包名 | 版本 | 许可证 | 风险评级 |
| :--- | :--- | :--- | :--- |
| `skyfield` | `1.55` | MIT | 🟢 安全 |
| `jplephem` | `2.24` | MIT | 🟢 安全 |
| `sgp4` | `2.27` | MIT | 🟢 安全 |
| `tzdata` | `2026.6` | Apache-2.0 | 🟢 安全 |
| `lunar_python` | `1.4.9` | MIT | 🟢 安全 |
| `iztro-py` | `0.5.0` | Unknown（核验实为 MIT） | 🟢 安全（元数据缺失） |
| `kinliuren` | `0.1.2.9` | MIT | 🟢 安全 |
| `kintaiyi` | `0.2.3` | MIT | 🟢 安全 |
| `kinqimen` | `0.0.6.6` | MIT | 🟢 安全 |
| `sxtwl` | `2.0.6` | BSD | 🟢 安全 |
| `ephem` | `4.2.1` | MIT | 🟢 安全 |
| `convertdate` | `2.5.1` | MIT | 🟢 安全 |
| **`PyMeeus`** | **`0.5.12`** | **LGPLv3** | **🟡 关注（玛雅历传递依赖，服务端动态调用不传染）** |
| `fastapi` / `starlette` / `uvicorn` / `websockets` | `0.165.2` / `1.10.0` / `0.56.0` / `17.4` | MIT / BSD-3-Clause | 🟢 安全 |
| `langgraph` / `langchain-core` / `langchain-openai` / `openai` | `1.2.25` / `1.9.2` / `1.8.8` / `3.66.0` | MIT / Apache-2.0 | 🟢 安全 |
| `pydantic` / `pydantic-settings` / `aiosqlite` / `numpy` / `pypinyin` / `cn2an` | 详见环境 | MIT / BSD / Apache-2.0 | 🟢 安全 |
| 其余传递依赖（`httpx`、`anyio`、`tiktoken`、`pytest` 等） | 详见环境 | MIT / BSD / Apache-2.0 / MPL-2.0 / PSF-2.0 | 🟢 安全 |
