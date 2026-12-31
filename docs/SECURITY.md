# Security and privacy

- The installed app stores a Gemini key entered in setup in Windows Credential Manager. A local environment variable can override it, and source runs also accept an untracked .env. The key is sent as an authentication header and omitted from app logs.
- Mic transmission starts only while push-to-talk or open mic is enabled. Audio stays in bounded memory. The screen tool sends only the exact monitor or window JPEG preview you approve.
- Web content, screen text, and documents are data. The model's only exposed tool reads status. Only the user's typed commands and directly addressed user transcripts reach the command router.
- Files are resolved under an explicit workspace root. Downloads are bound to one explicit public HTTPS origin or the local fixture origin, with size limits, no redirects, and create-only output. The browser engine parses a bounded static snapshot with scripts and secondary requests disabled and inherits no signed-in browser data.
- The simulated message requires native approval for its exact normalized content and revision. Its effect is local only.
- SQLite stores job data, reminders, and user-saved memories. Local filesystem permissions control access.
- Conversation text retention is off by default. When enabled, up to 40 redacted recent turns are retained locally and can be cleared in Settings.
- Wake detection is opt-in and uses the local Windows speech recognizer. The detector receives microphone audio on the PC. Starting a Gemini open-mic session after a wake requires a separate opt-in. Start at sign-in is also opt-in.
- The app communicates with WisperDive over private stdio. Its native engine retains the MIT notice.
