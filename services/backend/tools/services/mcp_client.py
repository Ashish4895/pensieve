from __future__ import annotations

import asyncio
import os
import sys
from contextlib import asynccontextmanager
from typing import Any

from django.conf import settings
from mcp import Client, StdioServerParameters

from tools.crypto import decrypt_env
from tools.models import McpServer


# The MCP library adds its own safe defaults (PATH, HOME and similar) to these.
_INHERITED_ENV_VARS = (
    "LANG",
    "LC_ALL",
    "TZ",
    "TMPDIR",
    "SSL_CERT_FILE",
    "SSL_CERT_DIR",
)
# The builtin server is our own code and boots Django to search documents.
_BUILTIN_ENV_VARS = (
    "DJANGO_SETTINGS_MODULE",
    "DJANGO_SECRET_KEY",
    "DEBUG",
    "DATABASE_URL",
    "POSTGRES_DB",
    "POSTGRES_USER",
    "POSTGRES_PASSWORD",
    "POSTGRES_HOST",
    "POSTGRES_PORT",
    "REDIS_URL",
    "GEMINI_API_KEY",
)


# Set by the server side for the builtin process only; names whose documents it
# may search. It is never part of a tool's schema or arguments.
OWNER_ENV_VAR = "PENSIVE_OWNER_ID"


def _child_env(server: McpServer, owner_id: int | None = None) -> dict[str, str]:
    """Build the environment for a tool process from an allowlist.

    The application's secrets are never inherited by external servers: they get
    only what an admin configured on the server row.
    """
    names = _INHERITED_ENV_VARS
    if server.is_builtin:
        names += _BUILTIN_ENV_VARS
    inherited = {name: os.environ[name] for name in names if name in os.environ}
    env = {**inherited, **decrypt_env(server.env_ciphertext)}
    # Only the caller of this one run decides the owner: nothing inherited or
    # configured may pick whose documents the builtin server searches.
    env.pop(OWNER_ENV_VAR, None)
    if server.is_builtin and owner_id is not None:
        env[OWNER_ENV_VAR] = str(int(owner_id))
    return env


def build_stdio_params(
    server: McpServer, owner_id: int | None = None
) -> StdioServerParameters:
    env = _child_env(server, owner_id)
    if server.is_builtin:
        return StdioServerParameters(
            command=sys.executable,
            args=["-m", "tools.pensieve_mcp"],
            env=env,
            cwd=str(settings.BASE_DIR),
        )
    if not server.command.strip():
        raise ValueError("MCP server command is required")
    args = server.args if isinstance(server.args, list) else []
    return StdioServerParameters(
        command=server.command.strip(),
        args=[str(a) for a in args],
        env=env,
        cwd=str(settings.BASE_DIR),
    )


@asynccontextmanager
async def mcp_session(server: McpServer, owner_id: int | None = None):
    params = build_stdio_params(server, owner_id)
    async with Client(params, mode="auto") as client:
        yield client


def _tool_text(result: Any) -> str:
    parts: list[str] = []
    content = getattr(result, "content", None) or []
    for block in content:
        text = getattr(block, "text", None)
        if text:
            parts.append(text)
    if parts:
        return "\n".join(parts)
    return str(result)


async def list_remote_tools(server: McpServer) -> list[dict]:
    async with mcp_session(server) as client:
        response = await client.list_tools()
        tools = []
        for tool in response.tools:
            schema = tool.input_schema
            if hasattr(schema, "model_dump"):
                schema = schema.model_dump(by_alias=True, exclude_none=True)
            annotations = tool.annotations
            if annotations is not None and hasattr(annotations, "model_dump"):
                annotations = annotations.model_dump(exclude_none=True)
            tools.append(
                {
                    "name": tool.name,
                    "title": getattr(tool, "title", None) or "",
                    "description": tool.description or "",
                    "input_schema": schema or {},
                    "annotations": annotations or {},
                }
            )
        return tools


async def call_remote_tool(
    server: McpServer, name: str, arguments: dict, owner_id: int | None = None
) -> str:
    async with mcp_session(server, owner_id) as client:
        result = await client.call_tool(name, arguments or {})
        return _tool_text(result)


def list_remote_tools_sync(server: McpServer) -> list[dict]:
    return asyncio.run(list_remote_tools(server))


def call_remote_tool_sync(
    server: McpServer, name: str, arguments: dict, owner_id: int | None = None
) -> str:
    return asyncio.run(call_remote_tool(server, name, arguments, owner_id))
