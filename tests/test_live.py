"""Opt-in tests for an authenticated Gemini project or interactive Windows desktop."""

import asyncio
import base64
import json
import os
import sys

import pytest
from websockets.asyncio.client import connect

from sasha.config import Settings
from sasha.dive import DiveDriver
from sasha.voice import URL, handshake, send
from sasha.windows import verify_window


@pytest.mark.skipif(os.environ.get("SASHA_TEST_LIVE_GEMINI") != "1", reason="Gemini live smoke is opt-in")
async def test_live_gemini_streams_pcm_without_microphone():
    settings = Settings.load()
    assert settings.gemini_key is not None, "Set GEMINI_API_KEY to run this test."
    headers = {"x-goog-api-key": settings.gemini_key.get_secret_value()}
    async with asyncio.timeout(20), connect(URL, additional_headers=headers) as socket:
        setup = handshake(settings, "warm")
        setup["system_instruction"] = "Greet immediately with just the words Sasha is online."
        await send(socket, setup)
        while True:
            response = json.loads(await socket.recv())
            assert response["event_type"] != "error", "Gemini refused the test session."
            if response["event_type"] == "interaction.created":
                break

        async def stream_silence():
            data = base64.b64encode(bytes(3200)).decode("ascii")
            while True:
                await send(socket, {"event_type": "input.audio.append", "data": data})
                await asyncio.sleep(0.1)

        task = asyncio.create_task(stream_silence())
        try:
            async for message in socket:
                event = json.loads(message)
                assert event["event_type"] != "error", "Gemini returned a streaming error."
                if event["event_type"] == "output.audio.append":
                    assert base64.b64decode(event["data"], validate=True)
                    break
            else:
                pytest.fail("Gemini closed without returning audio.")
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        await send(socket, {"event_type": "interaction.complete"})


@pytest.mark.skipif(sys.platform != "win32" or os.environ.get("SASHA_TEST_LIVE_DESKTOP") != "1",
                    reason="Native desktop smoke is opt-in")
async def test_live_native_driver_opens_calculator():
    driver = DiveDriver(Settings.load().dive_exe)
    assert "desktop_act" in await driver.capabilities()
    await driver.open_app("Calculator")
    assert await verify_window("Calculator")

