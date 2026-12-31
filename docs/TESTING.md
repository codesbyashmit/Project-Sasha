# Testing

```powershell
uv sync --locked
uv run --locked pytest -q
$env:QT_QPA_PLATFORM = 'offscreen'
uv run --locked python -m sasha --demo --smoke-test
Remove-Item Env:QT_QPA_PLATFORM
Push-Location .\wisperdive
cargo check --locked -p wisperdive-app
cargo build --locked -p wisperdive-app
Pop-Location
```

The suite uses temporary databases and a fake native driver. It injects a crash after PDF publication but before verification, reopens the database, verifies the existing file, and steers the remaining work to March. It also checks competing native jobs, stop, reminders, approvals, and voice playback buffers.

In the interactive demo, enter the compound request in the README. Check Jobs and Reminders. Say or type “Actually, only keep the March ones” while collecting. Use “Where were we?” after restart. The automated test reproduces the brief interruption window deterministically.

For a native smoke test, launch without demo mode and type “open Calculator”. Confirm that Sasha verifies the visible Calculator window. To check voice on the physical device, start a session and speak that command with “Sasha” in front. Use a non-sensitive display to test consented screen sharing.

The opt-in Windows checks use the current Gemini key, the compiled WisperDive executable, and Edge. The voice check sends synthetic silence and verifies a returned PCM chunk. The Edge check uses only the local fixture server.

```powershell
$env:SASHA_TEST_LIVE_GEMINI = '1'
$env:SASHA_TEST_LIVE_DESKTOP = '1'
$env:SASHA_TEST_LIVE_BROWSER = '1'
uv run --locked pytest -q
Remove-Item Env:SASHA_TEST_LIVE_GEMINI, Env:SASHA_TEST_LIVE_DESKTOP, Env:SASHA_TEST_LIVE_BROWSER
```
