import asyncio
import os
from pathlib import Path
from typing import Protocol

class DesktopDriver(Protocol):
    async def capabilities(self) -> frozenset[str]: ...
    async def open_app(self, app: str) -> None: ...


class DiveDriver:
    def __init__(self, executable: Path):
        self.executable = executable

    async def _call(self, name: str | None = None, arguments: dict | None = None):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        from mcp.types import TextContent

        if not self.executable.is_file():
            raise ValueError("WisperDive executable not found. Set SASHA_DIVE_EXE.")
        if self.executable.suffix.lower() != ".exe":
            raise ValueError("WisperDive must be a Windows executable.")
        params = StdioServerParameters(command=str(self.executable), args=["mcp"])
        with open(os.devnull, "w", encoding="utf-8") as errors:
            async with asyncio.timeout(12):
                async with stdio_client(params, errlog=errors) as (read, write):
                    async with ClientSession(read, write) as client:
                        await client.initialize()
                        catalog = {tool.name for tool in (await client.list_tools()).tools}
                        if name is None:
                            return frozenset(catalog)
                        if name not in catalog:
                            raise ValueError(f"WisperDive does not expose {name}.")
                        result = await client.call_tool(name, arguments)
                        text = " ".join(item.text for item in result.content if isinstance(item, TextContent))
                        if result.isError:
                            raise ValueError("WisperDive rejected the action.")
                        return text

    async def capabilities(self) -> frozenset[str]:
        return await self._call()

    async def open_app(self, app: str) -> None:
        await self._call("desktop_act", {"tool": "open_app", "args": {"app": app}})


class FakeDiveDriver:
    def __init__(self):
        self.opened: list[str] = []

    async def capabilities(self) -> frozenset[str]:
        return frozenset({"desktop_act", "desktop_status"})

    async def open_app(self, app: str) -> None:
        self.opened.append(app)

