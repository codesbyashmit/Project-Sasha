# Sasha

Sasha is a Windows tray assistant. It keeps jobs, reminders, and editable preferences in SQLite, talks through Gemini Live, and runs scoped native actions through WisperDive.

## Windows setup

Install Python 3.11–3.14 and [uv](https://docs.astral.sh/uv/getting-started/installation/). For native actions, install Rust and Visual Studio Build Tools with the Desktop development with C++ workload.

```powershell
Set-Location D:\Assistant
uv sync --locked
Push-Location .\wisperdive
cargo build --locked -p wisperdive-app
Pop-Location
uv run --locked python -m sasha
```

For cloud voice, set `GEMINI_API_KEY` in the process environment or use a local `.env` based on [.env.example](.env.example). Start voice in the HUD, wait for it to connect, then hold **Ctrl+Alt+F9** or **Hold to talk**. Say “Sasha, open Calculator” or “Sasha, remind me in two minutes to review.” **Open mic** enables duplex conversation until you stop it. **Ctrl+Alt+F12** stops voice and automation. Headphones reduce echo in the current audio pipeline.

Set `SASHA_DIVE_EXE` to override which executable Sasha launches. It discovers release and debug builds in the workspace. Launch WisperDive itself to use its red desktop notch.

## Demo

```powershell
uv run --locked python -m sasha --demo
uv run --locked pytest -q
```

Enter this request in the HUD.

> Collect the PDFs from these tabs; while that runs, summarize the sample project notes and remind me in 2 minutes to review them.

The demo binds a local fixture server on `127.0.0.1:18746`, uses explicit fixture URLs and a fake native driver, and keeps its data under `.sasha-demo`. Typed commands and reminders require no cloud key. Normal user state lives under `%LOCALAPPDATA%\Sasha`.

For the isolated browser path, enter `collect PDFs from http://127.0.0.1:18746/index.html` in demo mode. In normal mode, use a public HTTPS page with direct PDF links. Files land in the workspace's `collected` folder. This workflow needs Microsoft Edge.

Use `teach phrase my report => summarize notes.md` to save a shortcut. Selecting a project in the Memory tab scopes future edits and phrase resolution.

[Product brief](docs/PRODUCT.md) · [Research](docs/RESEARCH.md) · [Architecture](docs/ARCHITECTURE.md) · [Recovery](docs/RECOVERY.md) · [Security](docs/SECURITY.md) · [Testing](docs/TESTING.md) · [Limitations](docs/LIMITATIONS.md) · [Native engine MIT notice](wisperdive/LICENSE)

