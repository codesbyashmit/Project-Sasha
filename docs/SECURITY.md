# Security and privacy

- Keep the Gemini key in a local environment variable or an untracked .env. It is sent as an authentication header and omitted from app logs.
- Mic transmission starts only while push-to-talk or open mic is enabled. Audio stays in bounded memory. A single monitor frame can be sent after explicit consent. Review visible content before selecting the display.
- Web content, screen text, and documents are data. The model's only exposed tool reads status. Only the user's typed commands and directly addressed user transcripts reach the command router.
- Files are resolved under an explicit workspace root. Fixture downloads are bound to one local origin, with size limits, no redirects, and create-only output.
- The simulated message requires native approval for its exact normalized content and revision. Its effect is local only.
- SQLite stores job data, reminders, and user-saved memories. Local filesystem permissions control access.
- The app communicates with WisperDive over private stdio. Its native engine retains the MIT notice.

