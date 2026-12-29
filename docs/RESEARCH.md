# Integration research

Sources checked December 31, 2026.

| Integration | Verified interface | Boundaries |
| --- | --- | --- |
| Native engine v5.0.0 at `7f2f3055a46d1747dbe2acf898ff34bb1d8f0b0b` | Rust process, native Windows UI Automation, internal browser-tab discovery, voice steering, MCP stdio and loopback HTTP. [Retained server source](../wisperdive/crates/wisperdive-app/src/mcp.rs) | The MCP catalog contains one-shot observation, action, status, lens, and stop. It does not expose task handles, progress streaming, generic job resume, or isolated browser workers. |
| [MCP stdio](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports) | Line-delimited JSON-RPC. The engine announces protocol `2024-11-05`. Python MCP 1.30.0 is locked. | Sasha uses a private stdio child and invokes only an allowlisted native tool. |
| [Gemini Live Interactions](https://aistudio.google.com/docs/live-api/live-interactions) | Model `gemini-live-duplex-1`, WebSocket at `v1beta/interactions/live`, 16 kHz mono PCM in, 24 kHz mono PCM out, 1 FPS JPEG. Sasha uses websockets 16.1.1 and a header for authentication. | The [Duplex guide](https://aistudio.google.com/docs/live-api/duplex) describes continuous audio output. Sasha handles local playback interruption without relying on a turn-based interruption event. |
| [Gemini session management](https://aistudio.google.com/docs/live-api/session-management) | Live Interactions use `store: false` and support bounded reconnection. Detached Duplex sessions expire. [Model limits](https://aistudio.google.com/docs/models/gemini-live-duplex-1) | Durable jobs stay independent of voice sessions. |
| [SQLite WAL](https://www.sqlite.org/wal.html) | WAL allows readers alongside a writer. Sasha uses CPython SQLite with a busy timeout and enabled foreign keys. | A database commit and a native side effect need reconciliation if interrupted. |
| [Windows UI Automation](https://learn.microsoft.com/en-us/windows/desktop/winauto/uiauto-uiautomationoverview) | Semantic UI control and native window inspection. | Actions that need shared global input take turns. |
| [Qt for Python](https://doc.qt.io/qtforpython-6/) | PySide6 6.12.1 and qasync 0.29.1. Widgets, application tray, and display capture. | Verification on real devices is separate from offscreen tests. |
| [Playwright isolation](https://playwright.dev/python/docs/browser-contexts) | Playwright 1.66.1 starts Edge with a fresh browser context for every link discovery. See [browser channels](https://playwright.dev/python/docs/browsers) and [network routing](https://playwright.dev/python/docs/network). | Each context receives a bounded HTML snapshot with scripts and secondary network access disabled. Links must stay on the user's source origin. |

The native engine's [MIT license](../wisperdive/LICENSE) requires its copyright and permission notices to accompany substantial copies. Optional engine model downloads can be configured through a licensed mirror. The pinned payload sizes and SHA-256 digests remain in effect.

