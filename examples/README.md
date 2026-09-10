# 示例存档（真实 LLM 运行产出）

以下均为真实议会运行的原始产出（2026-09-10，LLM：GPT 中转 `codex-auto-review`，排盘引擎真实计算），可直接打开查看：

| 文件 | 说明 |
|---|---|
| **report-24schools.html** | ⭐ 全阵容 24 派议会完整报告页（单文件自包含，双击打开）。问"今年换工作是否可行，何时何方最利"，24 回合辩论、4 议题表决、少数派异见完整保留 |
| session-24schools-full.md | 上表报告的 Markdown 存档（生成报告页的源数据） |
| session-6schools-quick.md | 6 派小规模快速议会存档（同题，可对照门派数量对结论粒度的影响） |

**如何复现 / 生成自己的示例**：

```bash
# 跑一场真实议会（配置好 configs/llm_profiles.json 或 .env 之后）
.venv/Scripts/python.exe -m mystic.cli --question "你的问题" --type career \
  --birth 1990-05-21 --time 10:00 --male --place 北京 --name 张伟 \
  --char 成 --sitting 子山午向 --build-year 2015

# 把存档转成同款单文件报告页
.venv/Scripts/python.exe scripts/build_report_page.py archives/<存档>.md -o examples/my-report.html
```

示例中的生辰信息为测试用虚构数据。随机起卦的 seed 全部留档（见各存档"审计随机"字段），同 seed 可复现同一卦象。
