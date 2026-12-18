"""Tool processes must not inherit the application's secrets."""

import json
import sys

import pytest

from tools.crypto import encrypt_env
from tools.models import McpServer
from tools.services.mcp_client import call_remote_tool_sync, list_remote_tools_sync

SECRETS = {
    "DJANGO_SECRET_KEY": "test-django-secret",
    "GEMINI_API_KEY": "test-gemini-key",
    "DATABASE_URL": "postgres://u:p@127.0.0.1:1/db",
    "PENSIVE_BOOTSTRAP_PASSWORD": "test-bootstrap-password",
}

PROBE = '''
import json, os
from mcp.server import MCPServer

mcp = MCPServer("probe")


@mcp.tool()
def env() -> str:
    return json.dumps(dict(os.environ))


mcp.run(transport="stdio")
'''


@pytest.fixture
def secrets(monkeypatch):
    for name, value in SECRETS.items():
        monkeypatch.setenv(name, value)


def test_external_server_gets_only_its_configured_env(secrets, tmp_path):
    script = tmp_path / "probe.py"
    script.write_text(PROBE)
    server = McpServer(
        name="probe",
        command=sys.executable,
        args=[str(script)],
        env_ciphertext=encrypt_env({"PROBE_TOKEN": "configured"}),
    )

    child = json.loads(call_remote_tool_sync(server, "env", {}))

    assert child["PROBE_TOKEN"] == "configured"
    assert "PATH" in child
    assert not set(SECRETS) & set(child)
    assert not set(SECRETS.values()) & set(child.values())


def test_builtin_server_still_starts():
    server = McpServer(name="pensieve_mcp", is_builtin=True)

    names = [tool["name"] for tool in list_remote_tools_sync(server)]

    assert names == ["pensieve_search_documents"]
