import asyncio

from sasha import wake


async def test_wake_controller_starts_only_one_listener(monkeypatch):
    armed = asyncio.Event()
    detect = asyncio.Event()
    calls = []
    status = []
    raised = []

    async def fake_listener(executable, phrase, ready):
        calls.append(phrase)
        ready()
        armed.set()
        await detect.wait()

    monkeypatch.setattr(wake, "listen_once", fake_listener)
    controller = wake.WakeController(None, "Hey Sasha", status.append, lambda: raised.append(True))
    controller.start()
    controller.start()
    await asyncio.wait_for(armed.wait(), 1)
    assert calls == ["Hey Sasha"]
    assert "Listening locally" in status[0]
    detect.set()
    await asyncio.wait_for(controller.task, 1)
    assert raised == [True]
    await controller.stop()
    assert controller.task is None


async def test_wake_error_does_not_loop_on_failed_microphone(monkeypatch):
    async def failed_listener(*_):
        raise wake.WakeError("Microphone is unavailable")

    monkeypatch.setattr(wake, "listen_once", failed_listener)
    statuses = []
    controller = wake.WakeController(None, "Hey Sasha", statuses.append, lambda: None)
    controller.start()
    await asyncio.wait_for(controller.task, 1)
    controller.start()
    assert controller.task.done()
    assert statuses == ["Microphone is unavailable"]
