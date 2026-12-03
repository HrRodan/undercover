"""Unit tests for persistent read-only Qdrant MCP memory and RAG scoring."""

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agent import eval_metrics, main, memory
from backend.main import app


def test_seed_qdrant_memory_is_idempotent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify seeding writes facts once via MCP and skips when already persisted."""
    stored: list[dict[str, Any]] = []
    connections_seen: list[dict[str, Any]] = []

    class FakeStoreTool:
        name = "qdrant-store"

        async def ainvoke(self, payload: dict[str, Any]) -> str:
            stored.append(payload)
            return "stored"

    class FakeMCPClient:
        def __init__(self, servers: dict[str, Any]) -> None:
            connections_seen.append(servers["memory"])

        @asynccontextmanager
        async def session(self, _name: str) -> AsyncIterator[str]:
            yield "fake-session"

    async def fake_load_tools(_session: Any) -> list[Any]:
        return [FakeStoreTool()]

    monkeypatch.setattr(memory, "MultiServerMCPClient", FakeMCPClient)
    monkeypatch.setattr(memory, "load_mcp_tools", fake_load_tools)

    qdrant_dir = tmp_path / "qdrant_data"
    knowledge_path = tmp_path / "knowledge.json"
    knowledge_path.write_text(
        json.dumps(
            [
                {"topic": "products", "fact": "Halden Arc: a pocket projector."},
                {"topic": "events", "fact": "Storm Marisol named July 9, 2026."},
            ]
        ),
        encoding="utf-8",
    )

    # First run seeds all entries directly without an LLM
    count1 = memory.seed_qdrant_memory(
        local_path=qdrant_dir,
        collection_name="memory",
        knowledge_file=knowledge_path,
    )
    assert count1 == 2
    assert len(stored) == 2
    assert "QDRANT_READ_ONLY" not in connections_seen[0]["env"]

    # Simulate Qdrant local metadata created on disk, then verify second call is a no-op
    (qdrant_dir / "meta.json").write_text("{}", encoding="utf-8")
    assert memory.is_memory_seeded(qdrant_dir, "memory") is True
    count2 = memory.seed_qdrant_memory(
        local_path=qdrant_dir,
        collection_name="memory",
        knowledge_file=knowledge_path,
    )
    assert count2 == 0
    assert len(stored) == 2


def test_persistent_read_only_reader_and_qdrant_find_tool(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify read-only MCP session, qdrant-find tool, and result formatting."""
    connections_seen: list[dict[str, Any]] = []

    class FakeFindTool:
        name = "qdrant-find"

        async def ainvoke(self, payload: dict[str, Any]) -> list[dict[str, str]]:
            return [
                {
                    "text": json.dumps(
                        [
                            f"Results for '{payload['query']}'",
                            (
                                "<entry><content>Halden Arc: pocket projector."
                                "</content></entry>"
                            ),
                        ]
                    )
                }
            ]

    class FakeMCPClient:
        def __init__(self, servers: dict[str, Any]) -> None:
            connections_seen.append(servers["memory"])

        @asynccontextmanager
        async def session(self, _name: str) -> AsyncIterator[str]:
            yield "fake-ro-session"

    async def fake_load_tools(_session: Any) -> list[Any]:
        return [FakeFindTool()]

    monkeypatch.setattr(memory, "MultiServerMCPClient", FakeMCPClient)
    monkeypatch.setattr(memory, "load_mcp_tools", fake_load_tools)

    qdrant_dir = tmp_path / "qdrant_ro"
    qdrant_dir.mkdir(parents=True)
    (qdrant_dir / ".seeded.json").write_text('{"count": 1}', encoding="utf-8")
    (qdrant_dir / "meta.json").write_text("{}", encoding="utf-8")

    monkeypatch.setenv("QDRANT_LOCAL_PATH", str(qdrant_dir))
    monkeypatch.setenv("UNDERCOVER_MEMORY_ENABLED", "true")
    monkeypatch.setenv("UNDERCOVER_DB_PATH", str(tmp_path / "mem_tool.db"))
    monkeypatch.setattr(main, "backend", lambda: TestClient(app))

    try:
        output = main.qdrant_find.invoke({"query": "Halden Arc"})
        assert "Halden Arc: pocket projector." in output
        assert connections_seen[0]["env"]["QDRANT_READ_ONLY"] == "true"
        # Second search reuses the same persistent MCP session (only 1 connection)
        output2 = memory.search_memory("Halden Arc")
        assert "pocket projector" in output2
        assert len(connections_seen) == 1
    finally:
        memory.close_memory_reader()

    monkeypatch.setenv("UNDERCOVER_MEMORY_ENABLED", "false")
    assert memory.search_memory("anything") == "Memory search is disabled."


def test_found_fact_evaluator_and_format_helpers() -> None:
    """Verify found_fact scoring and MCP chunk formatting edge cases."""
    assert memory._format_mcp_result("plain text") == "plain text"
    assert memory._format_mcp_result([{"text": "raw"}, "extra"]) == "raw\nextra"
    assert memory._format_mcp_result(42) == "42"

    assert (
        eval_metrics.found_fact(
            {"retrieved": "Halden Arc: a pocket projector."},
            {"needs": ["Halden Arc: a pocket projector."]},
        )
        is True
    )
    assert (
        eval_metrics.found_fact(
            {"retrieved": "Something else."},
            {"needs": ["Halden Arc: a pocket projector."]},
        )
        is False
    )
    assert eval_metrics.found_fact({"retrieved": ""}, {"needs": []}) is None
    assert (
        eval_metrics.found_fact({"retrieved": ""}, {"needs": ["manual", "history"]})
        is None
    )

    evals_out = eval_metrics.score_claim_item(
        output={
            "decision": "approve",
            "payout": 500.0,
            "retrieved": "Storm Marisol named July 9",
        },
        expected_output={
            "decision": "approve",
            "payout": 500.0,
            "needs": ["Storm Marisol named July 9"],
        },
    )
    score_map = {e.name: e.value for e in evals_out}
    assert score_map["found_fact"] == 1
