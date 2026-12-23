"""The searched owner is set by the server, never by the model."""

import json
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model

from chatbot.models import Document, DocumentChunk
from tools.models import McpServer, ToolDefinition
from tools.services.mcp_client import OWNER_ENV_VAR, _child_env
from tools.services.registry import (
    DOCUMENT_SEARCH_TOOL,
    ensure_builtin_server,
    execute_tool,
)

User = get_user_model()
VEC = [0.1] * 3072


@pytest.fixture
def search_tool(db):
    server = ensure_builtin_server()
    return ToolDefinition.objects.create(
        mcp_server=server,
        name=DOCUMENT_SEARCH_TOOL,
        input_schema={"type": "object"},
        enabled=True,
    )


def test_execute_tool_supplies_owner_and_drops_model_supplied_ones(search_tool):
    user = User.objects.create_user(email="a@example.com", password="x")
    foreign = User.objects.create_user(email="b@example.com", password="x")

    with patch("tools.services.registry.call_remote_tool_sync", return_value="{}") as call:
        execute_tool(
            user=user,
            name=DOCUMENT_SEARCH_TOOL,
            arguments={
                "query": "q",
                "top_k": 2,
                "owner_id": foreign.pk,
                "user": foreign.pk,
                "PENSIVE_OWNER_ID": foreign.pk,
            },
        )

    args, kwargs = call.call_args
    assert args[2] == {"query": "q", "top_k": 2}
    assert kwargs["owner_id"] == user.pk


def test_other_tools_get_no_owner(db):
    server = McpServer.objects.create(name="ext", command="x", enabled=True)
    ToolDefinition.objects.create(mcp_server=server, name="other", enabled=True)
    user = User.objects.create_user(email="a@example.com", password="x")

    with patch("tools.services.registry.call_remote_tool_sync", return_value="") as call:
        execute_tool(user=user, name="other", arguments={"owner_id": 5})

    assert call.call_args.args[2] == {"owner_id": 5}
    assert call.call_args.kwargs["owner_id"] is None


def test_child_env_owner_only_for_builtin_and_overrides_config(monkeypatch):
    monkeypatch.setenv(OWNER_ENV_VAR, "999")
    builtin = McpServer(name="pensieve_mcp", is_builtin=True)
    external = McpServer(name="ext", command="x")

    assert _child_env(builtin, 7)[OWNER_ENV_VAR] == "7"
    assert OWNER_ENV_VAR not in _child_env(builtin)
    assert OWNER_ENV_VAR not in _child_env(external, 7)


def test_builtin_schema_has_no_owner_argument():
    from tools.services.mcp_client import list_remote_tools_sync

    tools = list_remote_tools_sync(McpServer(name="pensieve_mcp", is_builtin=True))

    assert set(tools[0]["input_schema"]["properties"]) == {"query", "top_k"}


@pytest.mark.django_db
def test_mcp_tool_searches_owner_plus_shared_only(monkeypatch):
    from tools.pensieve_mcp import pensieve_search_documents

    a = User.objects.create_user(email="a@example.com", password="x")
    b = User.objects.create_user(email="b@example.com", password="x")
    DocumentChunk.objects.create(source_name="shared.txt", content="s", embedding=VEC)
    for user, name in ((a, "a.txt"), (b, "b.txt")):
        doc = Document.objects.create(
            owner=user, filename=name, size_bytes=1, status=Document.Status.READY
        )
        DocumentChunk.objects.create(
            document=doc, source_name=name, content=name, embedding=VEC
        )

    def sources():
        with patch("chatbot.rag_helper.get_query_embedding", return_value=VEC):
            out = json.loads(pensieve_search_documents("q", top_k=10))
        return {r["source"] for r in out["results"]}

    monkeypatch.setenv("PENSIVE_OWNER_ID", str(a.pk))
    assert sources() == {"shared.txt", "a.txt"}
    monkeypatch.delenv("PENSIVE_OWNER_ID")
    assert sources() == {"shared.txt"}
    monkeypatch.setenv("PENSIVE_OWNER_ID", "not-a-number")
    assert sources() == {"shared.txt"}
    monkeypatch.setenv("PENSIVE_OWNER_ID", "99999")
    assert sources() == {"shared.txt"}
