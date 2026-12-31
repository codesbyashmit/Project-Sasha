import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path


class PathResources:
    def __init__(self):
        self.condition = asyncio.Condition()
        self.active: set[Path] = set()

    def available(self, path: Path) -> bool:
        return not any(path.is_relative_to(other) or other.is_relative_to(path) for other in self.active)

    @asynccontextmanager
    async def hold(self, path: Path) -> AsyncIterator[None]:
        async with self.condition:
            await self.condition.wait_for(lambda: self.available(path))
            self.active.add(path)
        try:
            yield
        finally:
            async with self.condition:
                self.active.remove(path)
                self.condition.notify_all()

