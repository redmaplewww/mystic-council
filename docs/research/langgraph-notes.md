# LangGraph 关键 API 要点（v1.2.11，2026-09）

> 调研确认的当前 API 现状与本项目用法决策。Python 最低 3.10。

## 1. 核心图 API（v1.x 稳定）

```python
from typing import Annotated
from operator import add
from typing_extensions import TypedDict
from langgraph.graph import StateGraph, START, END

class State(TypedDict):
    items: Annotated[list[dict], add]   # 并行写同一键必须声明 reducer，否则 last-write-wins 不确定
    counter: int                         # 默认 reducer：覆盖写
```

- 节点返回"部分状态更新"（dict），非全量
- 带 reducer 的键需要强制覆盖时用 `langgraph.types.Overwrite`
- 同一节点不要混用 `Command(goto=...)` 返回值与静态 `add_edge` 出边（两者都会执行）

## 2. 动态并行 fan-out：Send（本项目的多门派分发核心）

```python
from langgraph.types import Send

def fan_out(state):
    return [Send("reading", {"school_id": s}) for s in state["school_ids"]]

builder.add_conditional_edges("rituals", fan_out)
builder.add_edge("reading", "set_agenda")   # 所有并行副本汇合后进入
```

- `Send(node, state_fragment)` 为每个分支提供独立输入；并行副本写同一带 reducer 的键自动合并
- N 个并行节点 = 1 个 super-step

## 3. 人在回路：interrupt() + Command(resume=...)（起卦仪式核心）

```python
from langgraph.types import interrupt, Command

def rituals_node(state):
    # 单节点内顺序多次 interrupt 收集多个仪式：
    coin = interrupt({"school": "liuyao", "kind": "coin_toss"})
    cards = interrupt({"school": "tarot", "kind": "draw_cards"})
    return {"ritual_inputs": {"liuyao": coin, "tarot": cards}}
```

- 三要素：checkpointer + thread_id + JSON 可序列化 payload
- **resume 时节点从头重跑**：interrupt 之前的代码会再次执行，副作用须幂等（放在 interrupt 之后）
- 恢复：`graph.ainvoke(Command(resume=value), {"configurable": {"thread_id": ...}})`
- 多个并行分支同时 interrupt 时 resume 传 `{interrupt_id: value}` 映射

## 4. Checkpointing（辩论全程留档）

```python
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
checkpointer = AsyncSqliteSaver.from_conn_string("archives/sessions.db")
graph = builder.compile(checkpointer=checkpointer)
```

- 独立包 `langgraph-checkpoint-sqlite`（v0.2 起拆出）
- thread_id = 一场议会；`graph.get_state_history(config)` 可取全部历史（时间旅行回放）
- 从任意 checkpoint 重放：`config["configurable"]["checkpoint_id"] = ...; graph.ainvoke(None, config)`

## 5. 流式输出（辩论直播）

```python
async for chunk in graph.astream(inputs, config,
        stream_mode=["updates", "messages", "custom"], subgraphs=True):
    ...  # subgraphs=True 才能收到子图/Agent 内部的 LLM token
```

- `updates`=每步增量；`messages`=LLM token 二元组（metadata["langgraph_node"] 区分发言者）；`custom`=节点内 `get_stream_writer()` 自定义事件（摇卦动画等）
- 自定义事件：`from langgraph.config import get_stream_writer; writer({"type": "coin_flip", ...})`

## 6. 多智能体模式与辩论参考

- 官方包：langgraph-supervisor（层级分派）、langgraph-swarm（点对点 handoff，`Command(goto=...)`）
- 辩论拓扑无官方一级支持，社区成熟范式：**条件边控制回合数循环 + 议长节点裁决** 或 **Send 并行多视角 + 汇合投票**
- 参考：Deb8flow（Pro/Con+Moderator+FactChecker）、Multi-Agent-Debates-LangGraph、arXiv Multi-Agent Debate survey

## 7. LLM 接入（DeepSeek）

```python
from langchain_openai import ChatOpenAI
llm = ChatOpenAI(model="deepseek-chat",
                 base_url="https://api.deepseek.com/v1",
                 api_key=..., temperature=1.0, max_retries=3)
judge = llm.with_structured_output(SomePydanticModel)   # 投票/裁决 schema
```

## 8. 常见坑（本项目已规避）

1. **recursion_limit**：上限计 super-step 数；辩论循环必须显式设上限并保证条件边有 END 出口
2. 并行确定性：同 super-step 节点执行顺序不定但状态更新顺序确定（前提：共享键都有 reducer）
3. interrupt 重放副作用幂等
4. 子图流式必须 subgraphs=True
5. token 膨胀：辩论轮次只传立场摘要（≤300字/派），不传全文历史；议长持全量记录
