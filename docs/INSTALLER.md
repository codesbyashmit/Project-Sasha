# Windows installer

## Install and configure

1. Open `Sasha-Setup.exe` and choose an installation folder. The default is `%LOCALAPPDATA%\Programs\Sasha`. Setup runs for the current Windows user.
2. Open **Sasha** from the Start menu. Choose a workspace and optionally give Sasha a name to use and a note to remember. The note is editable in the **Memory** tab.
3. Enter a Gemini API key if you want cloud voice and screen sharing. Sasha stores it in Windows Credential Manager. Typed commands, reminders, and wake detection work without a key.
4. To enable the wake word, select **Listen locally for my wake phrase**. The default is **Hey Sasha**. Use **Test wake phrase** to check your microphone and pronunciation. Windows needs an English speech recognition language available.
5. Enable **Start Sasha in the tray when I sign in to Windows** if you want it available automatically. Closing the window leaves Sasha in the tray. Use **Quit** to exit the application and stop listening.

The wake phrase brings Sasha's window forward. If you also enable **Start an open-mic Gemini session after the wake phrase**, wait for the voice connection before speaking. For a supported command, say “Sasha, remind me in two minutes to review.” **Ctrl+Alt+F12** stops wake detection, voice, and automation. **Enable queue** in the **Jobs** tab allows wake detection and jobs to resume.

Use **Settings → Configure Sasha** to edit the profile. To save another preference, use **Memory** or type `remember meeting time = mornings`. Uninstall using Windows Installed Apps. Uninstalling leaves the workspace and local settings at `%LOCALAPPDATA%\Sasha`. You can remove a saved Gemini key in setup before uninstalling.

## Build the installer

Run from the repository root on Windows x64. You need Python, `uv`, Rust, Visual Studio Build Tools with C++ support, the Windows .NET Framework compiler and English speech support for local wake testing, and NSIS 3. The packager includes the runtime, native engine, wake helper, and Chromium headless shell in the installed application.

```powershell
.\packaging\build-windows.ps1 -NsisCompiler 'C:\Program Files (x86)\NSIS\makensis.exe'
```

This produces `dist\Sasha-Setup.exe` and an unpacked Windows bundle at `dist\Sasha\Sasha.exe`. Keep the bundle folder together if you run it without installing. Pass `-ReleaseEngine` to build the optimized WisperDive engine. The installer is unsigned.

The bundle smoke test launches Sasha and verifies PDF discovery using the bundled browser and a local fixture. The setup smoke test opens the wizard in preview mode.

```powershell
Start-Process .\dist\Sasha\Sasha.exe -ArgumentList '--setup', '--smoke-test' -Wait
Start-Process .\dist\Sasha\Sasha.exe -ArgumentList '--demo', '--smoke-test' -Wait
```

[NSIS](https://nsis.sourceforge.io/Download) · [PyInstaller runtime](https://pyinstaller.org/en/stable/runtime-information.html) · [Windows speech engine](https://learn.microsoft.com/en-us/dotnet/api/system.speech.recognition.speechrecognitionengine) · [Windows Credential Manager](https://learn.microsoft.com/en-us/windows/win32/api/wincred/nf-wincred-credwritew)
