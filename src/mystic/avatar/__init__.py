"""人格分身子系统：用户画像（五层+溯源+版本）→ 分身 Agent → 人生轨迹推演。

模块：
- profile.py    五层画像模型 + 特质溯源 + 路径更新
- bank.py       访谈题库加载（data/avatar_questions.json）
- builder.py    存量挖掘（memory.db 历史 → 画像初稿）
- mystic_layer.py 命理层（确定性引擎派生人格面 + 张力分析）
- interview.py  自适应访谈（确定性映射更新 + 自由文本批量提炼）
- calibrate.py  校准环（held-out 情境题 + 历史回测）
- persona.py    分身 Agent（对话/决策/选方向）
- nodes.py      关键节点骨架提取（八字大运/吠陀大运/占星行运/人生里程碑）
- trajectory.py 轨迹推演（节点循环 + 岔路 + 综述）
"""
