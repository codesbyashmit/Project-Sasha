# Project Sasha

Sasha is a Windows desktop assistant for collecting PDFs, summarizing project notes, and setting reminders. Its tray app keeps job progress in SQLite so you can close Sasha, reopen it, and see which files were verified and what still needs attention. Type commands in the app or connect Gemini Live for voice.

## Install on Windows

Run `Sasha-Setup.exe` from a packaged build, then open **Sasha** from the Start menu. The setup wizard lets you choose a workspace, save a note, connect Gemini, and opt in to local wake detection and sign-in startup. Use **Settings → Configure Sasha** to change those choices later.

The installer includes the Python runtime, WisperDive, and a browser engine. For the installer build command and wake-word instructions, see the [Windows installer guide](docs/INSTALLER.md).

## Try the demo

Install Python 3.11–3.14 and [uv](https://docs.astral.sh/uv/getting-started/installation/), then run these commands in PowerShell.

```powershell
git clone https://github.com/codesbyashmit/Project-Sasha.git
Set-Location .\Project-Sasha
uv sync --locked
uv run --locked python -m sasha --demo
```

The built-in demo runs with sample files and a simulated desktop driver. You can try it without a Gemini key or a Rust build. Paste this into the command box and press Enter.

> Collect the PDFs, while that runs, summarize the sample project notes and remind me in 2 minutes to review them.

The **Jobs** tab shows the PDF collection and notes summary. **Reminders** shows the scheduled review. Completed PDFs appear in `.sasha-demo\collected`. Ask `where were we` after reopening the demo to see the persisted state.

To try PDF discovery with Microsoft Edge installed, enter `collect PDFs from http://127.0.0.1:18746/index.html` in demo mode. The demo uses local port `18746` and stores its database separately from normal app data.

## Use Sasha in your workspace

Launch from the repository root after installing dependencies. Sasha uses the current directory as its workspace by default. Set `SASHA_WORKSPACE` to work with files in another folder.

```powershell
uv run --locked python -m sasha
```

| Try this | What happens |
| --- | --- |
| `summarize notes.md` | Extracts a short summary from a Markdown or text file in the workspace. |
| `collect PDFs from <public HTTPS page>` | Finds direct PDF links on the selected page and saves verified downloads to `collected`. This uses an isolated Microsoft Edge context and follows links on the same origin. |
| `remind me in 2 minutes to review the report` | Saves a one-time reminder. Due reminders are processed while Sasha runs or when it next opens. |
| `status` | Shows job progress and pending reminders. Use **Jobs** for individual checkpoints and pause, resume, or cancel controls. |
| `teach phrase my report => summarize notes.md` | Saves `my report` as a shortcut. The project selected in **Memory** scopes the shortcut. |

Sasha can summarize notes and collect PDFs concurrently. On restart, it verifies downloads against saved checkpoints and flags unexpected file changes for review. See [recovery behavior](docs/RECOVERY.md) and [current limits](docs/LIMITATIONS.md).

### Enable desktop actions

Install Rust through rustup and Visual Studio Build Tools with the **Desktop development with C++** workload. Build the bundled WisperDive engine from the repository root.

```powershell
Push-Location .\wisperdive
cargo build --locked -p wisperdive-app
Pop-Location
```

Restart Sasha and enter `open Calculator` or `open Notepad`. Sasha checks that the requested window is visible. It discovers the release or debug build under `wisperdive\target` in the configured workspace. Set `SASHA_DIVE_EXE` to the full path to `wisperdive.exe` if you build it elsewhere or use a different workspace. Launch WisperDive directly to use its red desktop notch.

### Enable voice and screen sharing

Create a local `.env` from [.env.example](.env.example) and fill in `GEMINI_API_KEY`. You can also set the key in the PowerShell environment before launch.

```powershell
if (-not (Test-Path -LiteralPath .env)) { Copy-Item .env.example .env }
```

1. Restart Sasha and select **Start voice**.
2. When connected, hold **Ctrl+Alt+F9** or **Hold to talk**. Prefix spoken commands with **Sasha**, as in “Sasha, remind me in two minutes to review the report.” Use **Open mic** for hands-free conversation during the session. Headphones help reduce echo.
3. To share a screen or window, select **Share one screen frame**, review the image, and approve it. Gemini receives the approved frame.

**Ctrl+Alt+F12** stops voice and automation. Select **Enable queue** in **Jobs** when you are ready to run more work. Closing the window hides Sasha when the tray is available. Use **Quit** from the tray menu to exit.

## Configuration and data

| Variable | Default or purpose |
| --- | --- |
| `GEMINI_API_KEY` | Enables Gemini Live voice and screen sharing. Keep the key in your environment or untracked `.env`. |
| `SASHA_WORKSPACE` | Directory Sasha uses for project files and downloads. Defaults to the launch directory. |
| `SASHA_DATA_DIR` | Stores the database and logs. Defaults to `%LOCALAPPDATA%\Sasha` on Windows. |
| `SASHA_DIVE_EXE` | Overrides the path to the bundled WisperDive executable. |
| `SASHA_LIVE_MODEL` | Defaults to `gemini-live-duplex-1`. |
| `SASHA_VOICE` | Defaults to `Kore`. |

Jobs, reminders, and preferences are stored locally. Saving recent conversation text is opt-in under **Settings**. The mic transmits during push-to-talk or an active open-mic session, and screen sharing requires approval for each frame. [Security and privacy](docs/SECURITY.md)

## Development

```powershell
uv run --locked pytest -q
uv run --locked python -m sasha --demo --smoke-test
```

`sasha/` contains the Python tray app, command router, scheduler, and integrations. `wisperdive/` contains the bundled Rust engine. See the [architecture](docs/ARCHITECTURE.md) and [testing guide](docs/TESTING.md) for the job lifecycle and opt-in Gemini, Edge, and native desktop checks.

[Product brief](docs/PRODUCT.md) · [Integration research](docs/RESEARCH.md) · [WisperDive MIT notice](wisperdive/LICENSE)
