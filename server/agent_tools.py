"""In-process MCP actions bound to already-authorized NotaDance resources."""

import asyncio
from typing import Literal

from fastapi import HTTPException
from mcp.server import MCPServer
from pydantic import BaseModel
from pydantic_ai.mcp import MCPToolset


class ToolJob(BaseModel):
    id: str
    status: str


class ToolResult(BaseModel):
    job: ToolJob | None = None
    error: str | None = None
    code: int = 502


async def start_mcp_job(tool: Literal['transcoda', 'inspire'], start, emit):
    """Call the one tool selected by the user's explicit action."""
    label = {'transcoda': 'Transcoda recognition', 'inspire': 'INSPIRE synthesis'}[tool]
    server = MCPServer('NotaDance')
    emit('tool', label=label, status='running')

    @server.tool(name=tool)
    async def queue() -> ToolResult:
        """Queue this action for the resource confirmed in NotaDance."""
        try:
            return ToolResult(job=ToolJob.model_validate(await asyncio.to_thread(start)))
        except HTTPException as exc:
            return ToolResult(error=str(exc.detail), code=exc.status_code)

    result = await MCPToolset(server, id=f'notadance-{tool}').call_tool_for_app(tool)
    output = ToolResult.model_validate(result.get('structuredContent') or {})
    if not output.job:
        raise HTTPException(output.code, output.error or f'{label} did not return a task.')
    emit('tool', label=label, status='completed')
    return output.job.id
