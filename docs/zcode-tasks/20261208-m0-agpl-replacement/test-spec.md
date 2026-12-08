# 对应测试文档：M0 —— AGPL 占星库彻底替换与全依赖开源协议审计

## 0. 元信息

- **对应开发文档**：`./dev-spec.md`
- **日期 / 版本**：`2026-12-08 / v1.0`
- **测试范围**：单元测试 / 天文精度交叉验证 / 边界与时区测试 / AGPL 静态清零检查 / 全量回归测试 / 依赖许可证审计

---

## 1. 测试环境与数据隔离约束

- **运行环境**：在 `F:\Antigravity\mystic-council\.venv` 下使用 Python 3.12（或 3.10/3.11），安装 `pip install -e ".[dev,ziwei-py]"`，确认**未安装** `kerykeion` 与 `pyswisseph`。
- **离线 LLM 隔离**：运行测试时一律设置 `MYSTIC_FAKE_LLM=1`，严禁触发真实付费 LLM API。
- **星历缓存隔离**：`de421.bsp` 存放于默认缓存目录或 `MYSTIC_EPHEMERIS_DIR`，不得污染仓库根目录或被 `git status` 显示为 untracked。

---

## 2. 需求↔用例追溯矩阵（REQ ↔ TC Matrix）

| 用例编号 | 映射需求 | 测试层级 | 测试场景简述 | 预期判定标准（Pass Criteria） |
|---|---|---|---|---|
| `TC-01` | `REQ-01` | 静态/环境 | AGPL 依赖清零检查 | `pyproject.toml`、`src/` 与 `.venv` 均无 `kerykeion`/`pyswisseph`/`swisseph` |
| `TC-02` | `REQ-02` | 单元/精度 | 天文底座核心精度与象限校验 | 春分点太阳黄经 `0°±0.1°`、日出 ASC 逼近太阳黄经、逆行判定、Lahiri 岁差 `~23.86°@2000`、太阳回退 88° 精度 `< 0.01°` |
| `TC-03` | `REQ-02` | 边界/负向 | 高纬度 Placidus 降级、多时区转换与超界年份异常 | `lat=70°` 优雅降级为 Whole Sign；美东/伦敦/东京时区转 UTC 准确；年份 `1800` 抛出 `EngineError` |
| `TC-04` | `REQ-03` | 单元/集成 | 西方占星引擎完整契约与行运验证 | 返回全部约定中文键、12 宫头完整、本命相位与行运格式正确、`INP_F` 太阳狮子/上升射手通过 |
| `TC-05` | `REQ-04` | 单元/集成 | 吠陀占星引擎完整契约与大运验证 | 恒星黄道与回归黄道差 ~24°、`INP_F` 月宿 `Shatabhisha`、首运 `罗睺(Rahu)`、与 `avatar/mystic_layer.py` 兼容 |
| `TC-06` | `REQ-05` | 单元/集成 | 人类图双盘完整契约与设计日期验证 | 13 天体激活完整、太阳回退 88° 设计日期早于出生约 88–90 天、缺失出生时间抛出 `EngineError` |
| `TC-07` | `REQ-06` | 全量回归 | 既有全部测试套件端到端回归 | `pytest tests/ -q` 100% 通过（含全部既有 70–84+ 项与新增 M0 专项测试） |
| `TC-08` | `REQ-07` | 审计 | 第三方依赖许可证全量扫描 | 生成 `license-audit.md`，0 个 AGPL 包留存，所有依赖协议透明列明 |

---

## 3. 详细测试用例规格

### TC-01：AGPL 依赖清零检查（覆盖 `REQ-01`）
- **实现位置**：`tests/test_ephemeris_agpl_free.py::test_no_agpl_imports_or_deps`
- **核心断言（严禁删除或弱化）**：
  1. 读取 `pyproject.toml`，断言文本中不含 `kerykeion` 与 `pyswisseph`。
  2. 遍历 `src/mystic/` 下全部 `.py` 文件，断言不包含 `import kerykeion`、`from kerykeion`、`import swisseph`、`from swisseph`。
  3. 检查 `importlib.util.find_spec("kerykeion") is None` 且 `find_spec("swisseph") is None`。

### TC-02：天文底座核心精度校验（覆盖 `REQ-02`）
- **实现位置**：`tests/test_ephemeris_agpl_free.py::test_ephemeris_astronomical_accuracy`
- **核心断言**：
  1. **春分点基准**：`2000-03-20 07:35 UTC` 太阳回归黄经在 `[-0.1°, +0.1°]`（即 `< 0.1` 或 `> 359.9`）。
  2. **Lahiri 岁差基准**：`2000-01-01 12:00 UTC` 的 `lahiri_ayanamsa` 在 `[23.80, 23.92]` 度之间；`2026-01-01` 在 `[24.15, 24.30]` 度之间。
  3. **上升点象限与太阳一致性**：检验某明确已知算例（如北京 `39.9°N, 116.4°E` 在春分日出约 `2000-03-20 22:18 UTC` 附近）上升点落在白羊初度附近（误差 `< 5°`），确认绝无 180° 反转。
  4. **太阳回退 88° 精度**：对 `1990-05-21 02:00 UTC` 调用 `find_sun_longitude_before(dt, 88.0)`，重新计算该时刻太阳黄经，与 `(birth_sun_lon - 88.0) % 360` 的圆周差 `< 0.01°`。
  5. **逆行判定**：太阳、月亮 `retrograde` 恒为 `False`；至少验证一个已知水星逆行日期（如 `2024-04-10 12:00 UTC`）返回 `mercury.retrograde is True`，已知顺行日期（如 `2024-05-15 12:00 UTC`）返回 `False`。

### TC-03：高纬度降级、全球时区与超界年份容错（覆盖 `REQ-02`）
- **实现位置**：`tests/test_ephemeris_agpl_free.py::test_ephemeris_edge_cases`
- **核心断言**：
  1. `lat=70.0, lon=25.0`（北极圈内）调用 `compute_houses(..., system="placidus")` 不抛异常，优雅降级且 `result["system"] == "Whole Sign"`，`len(result["cusps"]) == 12`。
  2. `to_utc(datetime(2024, 7, 1, 12, 0), tz_name="America/New_York")` 返回 `2024-07-01 16:00 UTC`（正确处理夏令时 EDT = UTC-4）；`tz_name="Asia/Tokyo"` 返回 `03:00 UTC`。
  3. 传入超界年份 `datetime(1800, 1, 1, 0, 0, tzinfo=timezone.utc)` 抛出 `EngineError`。

### TC-04：西方占星引擎完整契约（覆盖 `REQ-03`）
- **实现位置**：`tests/test_ephemeris_agpl_free.py::test_astrology_contract_and_transits` + 既有 `tests/test_engines.py::test_astrology_natal`
- **核心断言**：
  1. 返回字典包含全部约定键：`出生`、`宫位制`、`本命行星`、`十二宫头`、`本命相位`、`当前行运`、`时辰提示`、`断法要领`。
  2. `本命行星` 包含全部 10 行星 + `上升` + `天顶`（共 12 项），`len(r["十二宫头"]) == 12`。
  3. 传入欧美出生城市经纬度与 `extras={"tz": "America/New_York"}` 正常运行无报错。
  4. `tests/test_engines.py::test_astrology_natal` 保持原样 100% 通过。

### TC-05：吠陀占星引擎完整契约与下游兼容（覆盖 `REQ-04`）
- **实现位置**：`tests/test_ephemeris_agpl_free.py::test_vedic_contract_and_avatar_compat` + 既有 `tests/test_engines.py::test_vedic_moon_nakshatra`
- **核心断言**：
  1. 返回包含 `上升Lagna`、`行星星座`（9 项含罗睺/计都）、`月亮宿`、`Vimshottari大运`。
  2. 调用 `mystic.avatar.mystic_layer` 与 `mystic.avatar.nodes` 中涉及 `vedic` 的路径正常产出节点，无 KeyError 或空异常。

### TC-06：人类图引擎完整契约与边界（覆盖 `REQ-05`）
- **实现位置**：`tests/test_ephemeris_agpl_free.py::test_humandesign_contract` + 既有 `tests/test_engines.py::test_humandesign_structure`
- **核心断言**：
  1. `len(r["13天体激活"]) == 13`，`设计日期` 早于出生日期 85–95 天之间。
  2. 出生时间未知时抛出 `EngineError`。

### TC-07：全量回归验证（覆盖 `REQ-06`）
- **执行命令**：
  ```powershell
  $env:MYSTIC_FAKE_LLM="1"
  .\.venv\Scripts\python.exe -m pytest tests/ -q --tb=short
  ```
- **核心断言**：退出码 `0`，0 failed，所有新增与既有测试均通过（仅允许原本依赖可选 `kinqimen` 的用例按其既有 `importorskip` 行为处理）。

### TC-08：依赖开源协议审计验证（覆盖 `REQ-07`）
- **验证标准**：`docs/zcode-tasks/20261208-m0-agpl-replacement/license-audit.md` 存在且列出 `.venv` 中实际已安装的依赖包及其 License，明确给出 AGPL/GPL 检查结论。

---

## 4. 必跑验证命令清单（Definition of Done）

```powershell
# 1. M0 专项测试
$env:MYSTIC_FAKE_LLM="1"
.\.venv\Scripts\python.exe -m pytest tests/test_ephemeris_agpl_free.py -q --tb=short

# 2. 全量回归测试
$env:MYSTIC_FAKE_LLM="1"
.\.venv\Scripts\python.exe -m pytest tests/ -q --tb=short

# 3. 语法编译检查 + git 状态检查（确认无 .bsp 等脏文件入仓）
.\.venv\Scripts\python.exe -m compileall -q src/
git status -sb
git diff --stat
```

---

## 5. ZCode 自测举证与反作弊约束

- 严禁修改 `tests/test_engines.py` 的既有断言、严禁使用 `pytest.mark.skip` 或 mock 绕过 `skyfield` 真实计算。
- 必须在最终汇报末尾逐条列出 `REQ-01..07` 与 `TC-01..08` 的真实执行结果、退出码与原始统计摘要。
