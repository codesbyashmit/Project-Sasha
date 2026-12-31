import asyncio

from sasha.resources import PathResources


async def test_path_lock_allows_independent_path_while_parent_is_held(tmp_path):
    resources = PathResources()
    nested = asyncio.Event()

    async def acquire_nested():
        async with resources.hold(tmp_path / "a" / "child"):
            nested.set()

    async with resources.hold(tmp_path / "a"):
        waiting = asyncio.create_task(acquire_nested())
        async with asyncio.timeout(1):
            async with resources.hold(tmp_path / "b"):
                await asyncio.sleep(0)
                assert not nested.is_set()
    async with asyncio.timeout(1):
        await waiting
    assert nested.is_set()

