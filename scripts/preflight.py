"""真实模式预检：验证 Key 连通性 + 单门派真实解读，再决定是否跑全场。

用法：
  .venv/Scripts/python.exe scripts/preflight.py
"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from mystic.config import get_settings  # noqa: E402
from mystic.llm import MysticLLM  # noqa: E402


async def main() -> int:
    s = get_settings()
    if not s.has_api_key or "REPLACE-ME" in s.deepseek_api_key:
        print("✗ 未检测到有效 DEEPSEEK_API_KEY（当前 .env 为占位符）")
        print("  请编辑 F:\\zcode\\mystic-council\\.env，把 DEEPSEEK_API_KEY=sk-REPLACE-ME 换成真实 Key")
        return 1

    print(f"• 端点: {s.llm_base_url}  模型: {s.llm_model}  档案: {s.llm_profile or '(env直配)'}")
    if s.no_temperature:
        print("• 检测到新一代模型：不发送 temperature 参数")
    llm = MysticLLM()
    if llm.fake:
        print("✗ MysticLLM 进入 fake 模式（Key 未生效），检查 .env 是否被正确读取")
        return 1

    print("• 连通性测试（一次最小调用）…")
    try:
        text = await llm.text("你是一个连通性测试器。", "请回复四个字：连通正常")
        print(f"✓ 连通正常，模型回复：{text.strip()[:40]}")
    except Exception as e:
        print(f"✗ 调用失败：{type(e).__name__}: {e}")
        return 1

    print("• 结构化输出测试…")
    try:
        from mystic.models import SchoolReading

        r = await llm.json(
            "你是八字命理传人。", "用户问：今年换工作是否可行。盘面：日主甲木，庚金七杀透干。给出解读。",
            SchoolReading,
        )
        print(f"✓ 结构化解读成功：{r.stance_summary[:60]}…（等级 {r.verdict_grade}，置信 {r.confidence}）")
    except Exception as e:
        print(f"✗ 结构化输出失败：{type(e).__name__}: {e}")
        return 1

    print("\n全部通过 ✓ 可运行真实议会：")
    print("  Web:  .venv\\Scripts\\python.exe -m uvicorn mystic.api.app:app --port 8420")
    print("  CLI:  .venv\\Scripts\\python.exe -m mystic.cli --question \"今年换工作是否可行\" "
          "--type career --birth 1990-05-21 --time 10:00 --male --place 北京")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
