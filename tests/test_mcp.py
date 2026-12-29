import pytest

mcp_mod = pytest.importorskip("app.mcp_server")


@pytest.mark.asyncio
async def test_mcp_exposes_10_tools_and_2_resources():
    tools = await mcp_mod.mcp.list_tools()
    resources = await mcp_mod.mcp.list_resources()
    assert len(tools) == 10
    assert {t.name for t in tools} == {
        "list_models",
        "pull_model",
        "delete_model",
        "chat",
        "generate",
        "chat_structured",
        "get_health",
        "get_metrics",
        "get_request_logs",
        "get_router_status",
    }
    assert len(resources) == 2
    assert {str(r.uri) for r in resources} == {"ollama://models", "ollama://health"}
