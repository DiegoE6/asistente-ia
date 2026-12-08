"""Las herramientas que ve el agente, en un orden fijo.

El orden y las definiciones no cambian dentro de una conversación: forman parte de lo que
firma cada bloque thinking (ver `app/agent/memory.py`).
"""

from app.agent.tools import history, manual, risk, work_orders
from app.agent.tools.base import Tool, ToolContext, ToolOutcome, TurnState

TOOLS: list[Tool] = [
    manual.TOOL,
    history.DESCRIBE_TOOL,
    history.QUERY_TOOL,
    risk.TOOL,
    work_orders.TOOL,
]
TOOLS_BY_NAME: dict[str, Tool] = {tool.name: tool for tool in TOOLS}

__all__ = ["TOOLS", "TOOLS_BY_NAME", "Tool", "ToolContext", "ToolOutcome", "TurnState"]
