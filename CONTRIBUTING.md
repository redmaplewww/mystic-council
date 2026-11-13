# 贡献指南

感谢你对玄学议会的兴趣！本项目是传统文化研究与工程实验的结合，欢迎任何形式的贡献。

## 开发环境

```bash
python -m venv .venv
.venv\Scripts\pip install -e ".[dev,ziwei-py]"
.venv\Scripts\python.exe -m pytest tests/ -q      # 70 项测试，全部离线运行
```

推荐 Python 3.11。所有测试都在 `MYSTIC_FAKE_LLM=1` 下运行，不需要 API Key、不访问网络。

## 提交前检查

- `pytest tests/ -q` 全绿
- 新增排盘引擎时：在 `src/mystic/engines/` 注册 `cast()`，并在 `tests/test_engines.py` 加锚定用例
- 新增门派时：在 `src/mystic/schools/registry.py` 注册，并在 `src/mystic/prompts/personas.py` 加人设
- 涉及前端改动：在浏览器中实际走一遍对应流程（含未登录/已登录两种状态）

## 代码约定

- 排盘引擎必须确定性：相同输入 + 相同 seed 输出相同；不得调用 LLM
- LLM 调用统一走 `MysticLLM`；fake 模式必须可用
- 用户数据必须按 `user_id` 隔离，新接口需要 `Depends(current_user)`
- 不要提交 `.env`、`configs/llm_profiles.json`、`archives/`（已在 .gitignore）

## 提交信息

使用 Conventional Commits 风格，例如：

```
feat: 新增决策树推演
fix: 修复登录态过期后 401 未跳转
docs: 补充引擎数据版本说明
```

## 数据与版权

新增签文、歌诀、牌义等数据集时，请确认属于公有领域或拥有再分发许可，并在代码注释与 PR 描述中注明来源。
