"""Persistent read-only Qdrant MCP memory client and idempotent direct seeder."""

import asyncio
import atexit
import json
import subprocess
import sys
import threading
from functools import partial
from pathlib import Path
from typing import Any

import langchain_mcp_adapters.sessions as mcp_sessions
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_mcp_adapters.tools import load_mcp_tools

from agent.config import get_agent_config

MCP_QDRANT_PACKAGE = "mcp-server-qdrant@0.8.1"
MCP_PYTHON_VERSION = "3.12.12"
_SEED_MARKER = ".seeded.json"
_SINGLETON_LOCK = threading.Lock()
_STATE: dict[str, "PersistentQdrantMCPReader | None"] = {"reader": None}


def _apply_windows_stdio_fix() -> None:
    """Point MCP stdio errlog to DEVNULL on Windows to avoid pipe errors."""
    if sys.platform == "win32":  # pragma: no cover
        mcp_sessions.stdio_client = partial(
            mcp_sessions.stdio_client, errlog=subprocess.DEVNULL
        )


def _build_mcp_connection(
    local_path: Path,
    collection_name: str,
    *,
    read_only: bool,
) -> dict[str, Any]:
    """Construct the stdio MultiServerMCPClient connection dict for Qdrant."""
    env: dict[str, str] = {
        "QDRANT_LOCAL_PATH": str(local_path.resolve()),
        "COLLECTION_NAME": collection_name,
    }
    if read_only:
        env["QDRANT_READ_ONLY"] = "true"
    return {
        "transport": "stdio",
        "command": "uvx",
        "args": ["--python", MCP_PYTHON_VERSION, MCP_QDRANT_PACKAGE],
        "env": env,
    }


def is_memory_seeded(local_path: Path, collection_name: str) -> bool:
    """Return True when the persistent Qdrant DB is already populated."""
    marker = local_path / _SEED_MARKER
    collection_dir = local_path / "collection" / collection_name
    meta_file = local_path / "meta.json"
    return marker.is_file() and (collection_dir.exists() or meta_file.is_file())


def _format_mcp_result(raw: Any) -> str:
    """Normalize LangChain MCP tool output into a readable plain-text string."""
    if isinstance(raw, str):
        return raw
    if isinstance(raw, list):
        parts: list[str] = []
        for chunk in raw:
            if isinstance(chunk, dict) and "text" in chunk:
                text = str(chunk["text"])
                try:
                    parsed = json.loads(text)
                    if isinstance(parsed, list):
                        parts.extend(str(item) for item in parsed)
                        continue
                except ValueError:
                    pass
                parts.append(text)
            else:
                parts.append(str(chunk))
        return "\n".join(parts)
    return str(raw)


async def _seed_qdrant_async(
    local_path: Path,
    collection_name: str,
    entries: list[dict[str, Any]],
) -> int:
    """Directly invoke Qdrant MCP qdrant-store for each fact without an LLM."""
    _apply_windows_stdio_fix()
    local_path.mkdir(parents=True, exist_ok=True)
    connection = _build_mcp_connection(local_path, collection_name, read_only=False)
    client = MultiServerMCPClient({"memory": connection})  # type: ignore[arg-type]
    async with client.session("memory") as session:
        tools = await load_mcp_tools(session)
        store_tool = next((t for t in tools if t.name == "qdrant-store"), None)
        if store_tool is None:
            raise RuntimeError("qdrant-store tool not found on Qdrant MCP server.")
        for entry in entries:
            await store_tool.ainvoke(
                {
                    "information": str(entry["fact"]),
                    "metadata": {"topic": str(entry.get("topic", "general"))},
                }
            )
    return len(entries)


def seed_qdrant_memory(
    local_path: Path | None = None,
    collection_name: str | None = None,
    knowledge_file: Path | None = None,
    *,
    force: bool = False,
) -> int:
    """Idempotently ingest external facts directly into persistent Qdrant storage."""
    cfg = get_agent_config()
    target_path = (local_path or cfg.qdrant_local_path).resolve()
    target_collection = collection_name or cfg.qdrant_collection_name
    source_file = (knowledge_file or cfg.knowledge_file).resolve()

    if not force and is_memory_seeded(target_path, target_collection):
        return 0

    entries: list[dict[str, Any]] = json.loads(source_file.read_text(encoding="utf-8"))
    count = asyncio.run(_seed_qdrant_async(target_path, target_collection, entries))
    marker_payload = {
        "count": count,
        "collection": target_collection,
        "source": str(source_file),
    }
    (target_path / _SEED_MARKER).write_text(
        json.dumps(marker_payload, indent=2), encoding="utf-8"
    )
    return count


class PersistentQdrantMCPReader:
    """Thread-safe wrapper holding one persistent read-only Qdrant MCP session."""

    def __init__(self, local_path: Path, collection_name: str) -> None:
        """Configure the persistent Qdrant path and collection name."""
        self._local_path = local_path.resolve()
        self._collection_name = collection_name
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._stop_event: asyncio.Event | None = None
        self._session_future: Any = None
        self._find_tool: Any = None
        self._query_lock: asyncio.Lock | None = None
        self._init_lock = threading.Lock()

    def _start_loop(self) -> asyncio.AbstractEventLoop:
        """Start the dedicated background asyncio event loop thread."""
        loop = asyncio.new_event_loop()
        ready = threading.Event()

        def _runner() -> None:
            asyncio.set_event_loop(loop)
            ready.set()
            loop.run_forever()

        thread = threading.Thread(
            target=_runner,
            name="qdrant-mcp-reader",
            daemon=True,
        )
        thread.start()
        ready.wait()
        self._loop = loop
        self._thread = thread
        return loop

    async def _run_session_lifecycle(
        self,
        ready: threading.Event,
        errors: list[BaseException],
    ) -> None:
        """Enter and exit the read-only MCP session within the exact same task."""
        _apply_windows_stdio_fix()
        connection = _build_mcp_connection(
            self._local_path, self._collection_name, read_only=True
        )
        client = MultiServerMCPClient({"memory": connection})  # type: ignore[arg-type]
        stop_event = asyncio.Event()
        self._stop_event = stop_event
        try:
            async with client.session("memory") as session:
                tools = await load_mcp_tools(session)
                find_tool = next((t for t in tools if t.name == "qdrant-find"), None)
                if find_tool is None:
                    raise RuntimeError(
                        "qdrant-find tool not found on read-only Qdrant MCP."
                    )
                self._find_tool = find_tool
                self._query_lock = asyncio.Lock()
                ready.set()
                await stop_event.wait()
        except BaseException as exc:
            errors.append(exc)
            ready.set()

    def _ensure_started(self) -> None:
        """Lazily initialize the persistent read-only MCP session once."""
        if self._find_tool is not None and self._loop is not None:
            return
        with self._init_lock:
            if self._find_tool is not None and self._loop is not None:
                return
            loop = self._start_loop()
            ready = threading.Event()
            errors: list[BaseException] = []
            self._session_future = asyncio.run_coroutine_threadsafe(
                self._run_session_lifecycle(ready, errors), loop
            )
            if not ready.wait(timeout=120):
                raise TimeoutError("Timed out starting read-only Qdrant MCP session.")
            if errors:
                raise errors[0]

    async def _query_async(self, query: str) -> str:
        """Execute one serialized read-only qdrant-find call on the MCP session."""
        if self._query_lock is None or self._find_tool is None:
            raise RuntimeError("Qdrant MCP reader session is not initialized.")
        async with self._query_lock:
            raw = await self._find_tool.ainvoke({"query": query})
        return _format_mcp_result(raw)

    def find(self, query: str) -> str:
        """Search the persistent Qdrant vector memory by semantic meaning."""
        self._ensure_started()
        if self._loop is None:
            raise RuntimeError("Qdrant MCP reader loop is not running.")
        future = asyncio.run_coroutine_threadsafe(self._query_async(query), self._loop)
        return future.result(timeout=60)

    def close(self) -> None:
        """Cleanly shut down the read-only MCP session in its owning task."""
        with self._init_lock:
            loop = self._loop
            stop_event = self._stop_event
            session_fut = self._session_future
            thread = self._thread
            self._loop = None
            self._stop_event = None
            self._session_future = None
            self._find_tool = None
            self._query_lock = None
            self._thread = None

        if loop is not None and loop.is_running():
            if stop_event is not None:
                loop.call_soon_threadsafe(stop_event.set)
            if session_fut is not None:
                session_fut.result(timeout=15)
            loop.call_soon_threadsafe(loop.stop)
        if thread is not None and thread.is_alive():
            thread.join(timeout=5)
        if loop is not None and not loop.is_closed():
            loop.close()


def get_memory_reader() -> PersistentQdrantMCPReader:
    """Return the process-wide persistent read-only Qdrant MCP reader."""
    with _SINGLETON_LOCK:
        reader = _STATE["reader"]
        if reader is None:
            cfg = get_agent_config()
            seed_qdrant_memory(
                local_path=cfg.qdrant_local_path,
                collection_name=cfg.qdrant_collection_name,
                knowledge_file=cfg.knowledge_file,
            )
            reader = PersistentQdrantMCPReader(
                local_path=cfg.qdrant_local_path,
                collection_name=cfg.qdrant_collection_name,
            )
            _STATE["reader"] = reader
        return reader


def search_memory(query: str) -> str:
    """Query the persistent read-only Qdrant vector database via MCP."""
    cfg = get_agent_config()
    if not cfg.memory_enabled:
        return "Memory search is disabled."
    return get_memory_reader().find(query)


def close_memory_reader() -> None:
    """Close and reset the process-wide Qdrant MCP reader if active."""
    with _SINGLETON_LOCK:
        reader = _STATE["reader"]
        _STATE["reader"] = None
    if reader is not None:
        reader.close()


atexit.register(close_memory_reader)


if __name__ == "__main__":  # pragma: no cover
    cfg = get_agent_config()
    inserted = seed_qdrant_memory()
    if inserted:
        print(f"Seeded {inserted} facts into {cfg.qdrant_local_path}")
    else:
        print(f"Persistent Qdrant memory already seeded at {cfg.qdrant_local_path}")
