# 开发文档：M0 —— AGPL 占星库彻底替换与全依赖开源协议审计

## 0. 元信息

- **任务名称**：`M0: 替换 AGPL 依赖（kerykeion / pyswisseph）为 MIT 商用安全天文底座（skyfield）并完成全依赖协议审计`
- **日期 / 版本**：`2026-12-08 / v1.0`
- **目标仓库**：`F:\Antigravity\mystic-council`
- **配套测试文档**：`./test-spec.md`（与本文档 `REQ-01..REQ-07` 一一映射）
- **仓库规则约束**：
  - 严禁修改前端 UI、账号系统、赛博分身业务逻辑或既有门派注册 ID（属于 M1/M2 范畴）。
  - 严禁将大体积二进制星历文件（`.bsp`）提交进 Git 仓库（须放缓存目录或 `.gitignore` 排除）。
  - 严禁写入任何密钥、Token、个人隐私数据；严禁擅自 `git push` 到远端。

---

## 1. 背景、目标与非目标（Scope & Non-Goals）

### 1.1 背景与要解决的问题
`mystic-council` 即将进行中英双语出海闭源商业化部署。当前 `pyproject.toml` 引入了两个 AGPLv3 协议依赖：
- `kerykeion>=4.0,<6`（被 `src/mystic/engines/astrology.py` 使用）
- `pyswisseph>=2.10`（被 `src/mystic/engines/astrology.py`、`vedic.py`、`humandesign.py` 使用）

AGPLv3 会在公网 SaaS 场景下产生开源传染风险，且 `pyswisseph` 在 Windows / Python 3.12 上存在 C 扩展编译障碍。

### 1.2 本次目标（Goals）
1. 在 `F:\Antigravity\mystic-council` 建立干净的本地 Python 虚拟环境（`.venv`），移除 `kerykeion` 与 `pyswisseph`。
2. 引入 MIT 协议的 `skyfield>=1.49` + `tzdata>=2024.1`（配合 NASA JPL 公有领域星历 `de421.bsp`），编写统一的纯 Python 天文计算底座 `src/mystic/engines/ephemeris.py`。
3. 无损迁移 `astrology.py`、`vedic.py`、`humandesign.py` 三个引擎至 `ephemeris.py`，保持输出结构、字段语义与现有下游调用方（`avatar/mystic_layer.py`、`avatar/nodes.py`、`tests/test_engines.py`）100% 兼容。
4. 对当前默认依赖树执行全量开源协议审计，输出 `docs/zcode-tasks/20261208-m0-agpl-replacement/license-audit.md`。

### 1.3 明确非目标（Non-Goals / 禁止越界项）
- 不修改 `web/static/*` 前端界面或 `src/mystic/api/auth.py` 登录逻辑。
- 不修改除 `astrology`、`vedic`、`humandesign` 以外的其他 21 个排盘引擎（即使协议审计中发现某些中文三式库存在协议疑问，**仅在审计报告中如实上报由 Gemini 裁决，不得擅自删除或改写它们**）。
- 不做中英双语 i18n 或付费系统（留待 M1/M2）。
- 不执行 `git push`。

---

## 2. 代码现状锚点（Verified Codebase Context）

| 文件路径 | 当前职责 | 关键符号 / 行号 | 本次变更类型 |
|---|---|---|---|
| `pyproject.toml` | 项目依赖定义 | `kerykeion>=4.0,<6` (L27), `pyswisseph>=2.10` (L28) | 修改 |
| `src/mystic/engines/ephemeris.py` | 统一 MIT 天文星历与占星几何计算底座 | 新建模块 | 新增 |
| `src/mystic/engines/astrology.py` | 西方占星本命盘 + 行运相位 | `cast` (L51-L103), `_transits` (L106-L136) | 修改 |
| `src/mystic/engines/vedic.py` | 吠陀恒星黄道 + 27 宿 + Vimshottari 大运 | `cast` (L37-L110) | 修改 |
| `src/mystic/engines/humandesign.py` | 人类图双盘 + 64 门 / 36 通道 / 9 中心 | `_body_lons` (L53), `_sun_lon` (L70), `cast` (L77-L196) | 修改 |
| `src/mystic/avatar/mystic_layer.py` | 赛博分身命理层（读取 `vedic` 返回值） | `_vedic_facets` (L70) | 只读参考（必须保持兼容） |
| `src/mystic/avatar/nodes.py` | 轨迹骨架（读取 `vedic`/`astrology` 返回值） | `_vedic_nodes` (L53), `_astro_nodes` (L76) | 只读参考（必须保持兼容） |
| `tests/test_engines.py` | 既有引擎回归断言 | `test_vedic_moon_nakshatra` (L135), `test_humandesign_structure` (L142), `test_astrology_natal` (L149) | 只读参考（必须 100% 通过） |
| `tests/test_ephemeris_agpl_free.py` | M0 专项精度、边界与无 AGPL 断言测试 | 新建测试文件 | 新增 |
| `.github/workflows/ci.yml` | GitHub Actions CI 配置 | 依赖安装步骤 (L24-L34) | 按需微调（保持 CI 绿灯） |

---

## 3. 编号需求清单（Requirements）

- **REQ-01（移除 AGPL 依赖并引入商用安全底座）**
  - 从 `pyproject.toml` 移除 `kerykeion` 与 `pyswisseph`，新增 `skyfield>=1.49` 与 `tzdata>=2024.1`。
  - 仓库源码（`src/`）中不得残留任何 `import kerykeion`、`from kerykeion`、`import swisseph`、`pyswisseph` 运行时依赖；新建 `.venv` 安装后确认未安装 `kerykeion` 与 `pyswisseph`。
- **REQ-02（实现纯 Python + Skyfield 天文底座 `src/mystic/engines/ephemeris.py`）**
  - 加载 NASA JPL 公有领域星历 `de421.bsp`（默认缓存目录支持环境变量 `MYSTIC_EPHEMERIS_DIR` 覆写，默认 `~/.cache/mystic-council/ephemeris`，单例线程安全缓存；若本地已有则零网络读取）。
  - 提供高精度确定性计算函数：
    1. 本地时间 + IANA 时区（或 UTC 偏移小时）→ UTC `datetime` 与 Skyfield `Time`（使用标准库 `zoneinfo.ZoneInfo`，兼容 `Asia/Shanghai`、`America/New_York`、`Europe/London`、`Asia/Tokyo` 等全球时区）。
    2. 十大天体（太阳、月亮、水星、金星、火星、木星、土星、天王星、海王星、冥王星）的地心视回归黄经（Tropical Ecliptic Longitude of date, `[0, 360)`）与逆行状态判定（太阳/月亮恒为 `False`，其余按 `t` 与 `t + 1h` 视黄经差 `< 0` 判定）。
    3. 平均北交点（Mean Lunar Node / Rahu）黄经（Meeus Ch.47 高精度公式，南交/Ketu = `(北交 + 180) % 360`）。
    4. 上升点（ASC）、中天（MC）及十二宫头计算：默认支持 **Placidus**（`|lat| >= 66°` 时优雅降级为 **Whole Sign** 并如实标注宫位制）与 **Whole Sign**（供吠陀 Lagna 使用）。
    5. **Lahiri Ayanamsa**（Chitra Paksha 标准公式）与恒星黄经转换（`sidereal = (tropical - ayanamsa) % 360`）。
    6. 太阳回退指定度数时刻求解器（用于人类图 `太阳回退 88°` 设计盘二分求解，精度 `< 10 秒`）。
  - 边界与异常处理：若查询年份超出 `de421.bsp` 覆盖范围（1900–2053），抛出清晰的 `EngineError` 说明支持范围。
- **REQ-03（无损迁移西方占星引擎 `src/mystic/engines/astrology.py`）**
  - 完全移除 `kerykeion` 与 `swisseph` 调用，改用 `ephemeris.py`。
  - 保持返回 dict 的所有顶层键完全兼容：`出生`、`宫位制`、`本命行星`（含十大行星 + `上升` + `天顶`，格式如 `"狮子 12.3°（9宫）"` / 逆行带 `"逆"`）、`十二宫头`（12 项）、`本命相位`（按 `ASPECTS_DEFS` 容许度计算并按容许度升序截断前 14 条）、`当前行运`（土/木/天/海/冥/火 对本命十大行星 + 上升，容许度 3°，截断前 10 条）、`时辰提示`、`断法要领`。
  - 修复原 `_transits` 硬编码 `- 8` 的时区假设：若 `moment` 带 `tzinfo` 则精确转 UTC，无 `tzinfo` 默认按 `inp.extras.get("tz") or "Asia/Shanghai"` 转 UTC。
- **REQ-04（无损迁移吠陀占星引擎 `src/mystic/engines/vedic.py`）**
  - 完全移除 `swisseph` 调用，改用 `ephemeris.py` 的 Lahiri 恒星黄经与 Whole Sign 上升 Lagna。
  - 保持返回 dict 全部顶层键与嵌套结构兼容（包括 `avatar/mystic_layer.py` 与 `avatar/nodes.py` 读取的字段：`出生`、`体系`、`上升Lagna`、`行星星座`、`月亮宿`、`Vimshottari大运`、`时辰提示`、`断法要领`）。
- **REQ-05（无损迁移人类图引擎 `src/mystic/engines/humandesign.py`）**
  - 完全移除 `swisseph` 调用，改用 `ephemeris.py` 计算出生盘（个性黑）与太阳回退 88° 盘（设计红）的 13 天体黄经与设计日期。
  - 保持返回 dict 全部顶层键、64 门 / 36 通道 / 9 中心 / 类型 / 策略 / 权威 / 人生角色 / 定义 / 轮回交叉与既有逻辑完全兼容。
- **REQ-06（全量既有测试与跨模块集成回归通过）**
  - 运行全量 `pytest tests/ -q`（`MYSTIC_FAKE_LLM=1`），确保 100% 通过，不得破坏赛博分身 `mystic_layer`、`nodes`、`trajectory`、`panorama` 与议会主图。
- **REQ-07（全量依赖开源许可证审计报告）**
  - 检查 `.venv` 中 `mystic-council` 全部直接与传递依赖的 License（可用 `importlib.metadata` 脚本导出），生成 `docs/zcode-tasks/20261208-m0-agpl-replacement/license-audit.md`，明确标出：
    - 确认 `kerykeion` / `pyswisseph` 已清零；
    - 列出所有依赖及其许可证；
    - 高亮标记任何仍存在 GPL / LGPL / AGPL / Unknown 许可证的第三方包及归属门派，供 Gemini 下一步裁决。

---

## 4. 详细技术设计（Detailed Design）

### 4.1 `src/mystic/engines/ephemeris.py` 接口契约
建议导出以下清晰接口（均为纯函数或线程安全单例缓存）：
```python
PLANET_KEYS = (
    "sun", "moon", "mercury", "venus", "mars",
    "jupiter", "saturn", "uranus", "neptune", "pluto",
)

def to_utc(dt: datetime, tz_name: str | None = None, tz_offset: float | None = None) -> datetime: ...
def get_ephemeris() -> tuple[Timescale, SpiceKernel]: ...  # 缓存 de421.bsp + timescale
def tropical_positions(dt_utc: datetime) -> dict[str, dict[str, float | bool]]:
    """返回 {body: {"lon": float [0,360), "retrograde": bool}}，含 10 行星 + mean_node + south_node"""
def lahiri_ayanamsa(dt_utc: datetime) -> float: ...
def sidereal_positions(dt_utc: datetime) -> dict[str, dict[str, float | bool]]: ...
def compute_houses(
    dt_utc: datetime, lat: float, lon: float, system: str = "placidus"
) -> dict:
    """返回 {"system": "Placidus"|"Whole Sign", "asc": float, "mc": float, "cusps": list[float] (len=12)}"""
def house_of_longitude(lon_deg: float, cusps: list[float]) -> int:
    """返回 1..12 宫位号"""
def find_sun_longitude_before(dt_utc: datetime, delta_deg: float = 88.0) -> datetime:
    """在 dt_utc 前 [75, 105] 天区间二分求解太阳黄经回退 delta_deg 的 UTC 时刻"""
```

### 4.2 关键天文学数学公式约束（严禁象限反转！）
1. **回归黄经**：使用 `earth.at(t).observe(body).apparent().frame_latlon(ecliptic_frame)`，取 `lon.degrees % 360.0`（注意 `skyfield.framelib.ecliptic_frame` 即为 J2000/of-date 确认——**请务必核实 `skyfield.framelib.ecliptic_frame`（真春分点 of-date）与 `ecliptic_J2000_frame` 的区别：占星必须使用 of-date 真春分点黄道坐标系 `ecliptic_frame`！**）。
2. **外行星在 `de421.bsp` 中的目标名**：`sun`, `moon`, `mercury`, `venus`, `mars`, `jupiter barycenter`, `saturn barycenter`, `uranus barycenter`, `neptune barycenter`, `pluto barycenter`（注意外行星在 JPL DE421 中必须用 `xxx barycenter`，不能直接写 `jupiter` 否则会报 `KeyError`！）。
3. **上升点 ASC 与中天 MC 象限校验**：
   - 当地恒星时角度 $\theta = (\text{t.gast} \times 15.0 + \text{lon}_{\text{east}}) \bmod 360^\circ$；
   - 真黄赤交角 $\varepsilon$（Meeus 公式，~23.439°）；
   - $\text{MC} = \text{atan2}(\sin\theta, \cos\theta \cos\varepsilon) \bmod 360^\circ$；
   - $\text{ASC} = \text{atan2}(\cos\theta, -(\sin\theta \cos\varepsilon + \tan\varphi \sin\varepsilon)) \bmod 360^\circ$；
   - **自检铁律**：在北半球中纬度日出时刻，ASC 必须接近太阳黄经（误差 `< 2°`）；`INP_F` 测试用例的上升点必须落在**射手座**（与现有 `tests/test_engines.py::test_astrology_natal` 一致）。
4. **平均北交点 Meeus 公式**：
   - $T = (\text{t.tt} - 2451545.0) / 36525.0$
   - $\Omega = (125.0445479 - 1934.1362891 T + 0.0020754 T^2 + T^3 / 467441.0 - T^4 / 60616000.0) \bmod 360.0$
5. **Lahiri Ayanamsa**：
   - $T = (\text{t.tt} - 2451545.0) / 36525.0$
   - $\text{Ayanamsa} = 23.857092 + 1.3969713 T + 0.000308 T^2$（度）。

### 4.3 容错与打包注意事项
- Windows 路径与 UTF-8 编码兼容。
- 在 `.gitignore` 中确认排除任何 `*.bsp` 文件，防止意外把星历二进制提交到仓库。
- `de421.bsp` 首次下载若遇网络波动，给出清晰的错误提示及 `MYSTIC_EPHEMERIS_DIR` 环境变量指引。

---

## 5. 逐文件实施清单（File-by-File Plan）

1. **`pyproject.toml`**（修改）：删除 `kerykeion` 与 `pyswisseph`，添加 `skyfield>=1.49`、`tzdata>=2024.1`。
2. **`.gitignore`**（检查/修改）：确保 `*.bsp` 被忽略。
3. **`src/mystic/engines/ephemeris.py`**（新增）：实现上述 MIT 星历与占星几何计算模块。
4. **`src/mystic/engines/astrology.py`**（修改）：迁移本命盘、十二宫、本命相位与行运相位到 `ephemeris.py`，修复时区处理。
5. **`src/mystic/engines/vedic.py`**（修改）：迁移恒星黄道、Lagna、月宿与大运前置计算到 `ephemeris.py`。
6. **`src/mystic/engines/humandesign.py`**（修改）：迁移 13 天体出生盘与太阳回退 88° 设计盘到 `ephemeris.py`。
7. **`.github/workflows/ci.yml`**（检查/微调）：如移除 `swig` 不影响其他可选库则清理，否则保持兼容；确保 CI 离线测试步骤能顺利获取 `de421.bsp` 或正常运行。
8. **`tests/test_ephemeris_agpl_free.py`**（新增）：覆盖 `test-spec.md` 全部 `TC-01..TC-07`。
9. **`docs/zcode-tasks/20261208-m0-agpl-replacement/license-audit.md`**（新增）：输出全依赖开源协议体检报告。

---

## 6. 安全、兼容性与遇阻上报规则

- 严禁硬编码任何 API Key/Token/个人隐私；测试全程设置 `MYSTIC_FAKE_LLM=1`。
- 若发现既有下游测试（如 `test_engines.py` 或 `test_avatar_*`）因任何微差（如边界度数差 0.05° 跨宫）失败，**不得修改原有测试断言来凑通过**，必须先核验天文公式精度并如实回报 Gemini 裁决。
