"""Official MCP Python SDK stdio server for one Job Radar account.

Uses `mcp.server.lowlevel.Server` and `mcp.server.stdio.stdio_server` so stdout
carries protocol messages only (with fd 0/1 diverted while serving) while
diagnostics go to stderr without arguments, results or exception text.
"""
from contextlib import suppress
from importlib.metadata import PackageNotFoundError, version
import io
import json
import logging

import anyio
from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server
from mcp.shared.exceptions import MCPError

from job_radar.agent_mcp import tools
from job_radar.platform.workspace import Baselines

BASELINE_MAX_ENTRIES = 512
BASELINE_MAX_BYTES = 8 * 1024 * 1024
READ_ONLY_INSTRUCTIONS = (
    'Read-only access to one Job Radar account: AI-triaged Inbox positions, briefs with cited evidence, Tracking, '
    'notes and AI budget usage. Nothing here changes the workspace, starts runs or spends AI credit. ' + tools.UNTRUSTED
)
WRITE_INSTRUCTIONS = (
    'Access to one Job Radar account: AI-triaged Inbox positions, briefs with cited evidence, Tracking, '
    'notes and AI budget usage. Read tools never change anything. Write tools use the dashboard\'s guards: '
    'pass the decision, revision or note hash you last read, and on a conflict read again instead of '
    'retrying blindly. start_run spends AI credit within the user\'s budgets; ask before calling it. '
    'Nothing here applies to jobs or contacts employers. ' + tools.UNTRUSTED
)
INSTRUCTIONS = WRITE_INSTRUCTIONS
log = logging.getLogger(__name__)


def _server_version():
    try:
        return version('job-radar')
    except PackageNotFoundError:
        return '0'


class _UnownedTextWrapper(io.TextIOWrapper):
    """Wrap a caller-owned binary stream without closing it on exit."""

    def close(self):
        with suppress(ValueError):
            self.detach()


def create_server(db_path, email, *, baselines=None, allow_writes=False):
    cache = baselines if baselines is not None else Baselines(
        max_entries=BASELINE_MAX_ENTRIES,
        max_bytes=BASELINE_MAX_BYTES,
    )
    specs = tools.definitions(allow_writes=allow_writes)
    allowed_tools = {spec['name'] for spec in specs}
    tool_list = [types.Tool.model_validate(spec) for spec in specs]

    async def handle_list_tools(ctx, params):
        return types.ListToolsResult(tools=tool_list)

    async def handle_call_tool(ctx, params):
        name = params.name
        if name not in allowed_tools:
            raise MCPError(types.INVALID_PARAMS, 'Unknown tool')
        try:
            data = await anyio.to_thread.run_sync(
                lambda: tools.call(
                    db_path, email, name, params.arguments,
                    baselines=cache, allow_writes=allow_writes,
                ),
            )
        except tools.ToolError as exc:
            return types.CallToolResult(
                content=[types.TextContent(type='text', text=str(exc))],
                is_error=True,
            )
        except Exception as exc:  # Never leak database paths, SQL or private values to the client.
            log.warning('mcp tool %s failed: %s', name, type(exc).__name__)
            return types.CallToolResult(
                content=[types.TextContent(type='text', text='Tool failed; see server logs.')],
                is_error=True,
            )
        return types.CallToolResult(
            content=[types.TextContent(type='text', text=json.dumps(data, ensure_ascii=False))],
            structured_content=data,
        )

    return Server(
        name='job-radar',
        version=_server_version(),
        instructions=WRITE_INSTRUCTIONS if allow_writes else READ_ONLY_INSTRUCTIONS,
        on_list_tools=handle_list_tools,
        on_call_tool=handle_call_tool,
    )


async def _serve(db_path, email, reader=None, writer=None, baselines=None, allow_writes=False):
    server = create_server(db_path, email, baselines=baselines, allow_writes=allow_writes)
    stdin_wrapper = _UnownedTextWrapper(reader, encoding='utf-8', errors='replace') if reader is not None else None
    stdout_wrapper = _UnownedTextWrapper(writer, encoding='utf-8') if writer is not None else None
    try:
        stdin = anyio.wrap_file(stdin_wrapper) if stdin_wrapper is not None else None
        stdout = anyio.wrap_file(stdout_wrapper) if stdout_wrapper is not None else None
        async with stdio_server(stdin=stdin, stdout=stdout) as (read_stream, write_stream):
            await server.run(read_stream, write_stream, server.create_initialization_options())
    finally:
        if stdout_wrapper is not None:
            with suppress(ValueError, OSError):
                stdout_wrapper.flush()
            stdout_wrapper.close()
        if stdin_wrapper is not None:
            stdin_wrapper.close()


def run(db_path, email, reader=None, writer=None, *, baselines=None, allow_writes=False):
    # Fail fast on a missing/unmigrated DB or wrong/inactive account before serving stdio.
    with tools.read_snapshot(db_path, email):
        pass
    anyio.run(_serve, db_path, email, reader, writer, baselines, allow_writes)
