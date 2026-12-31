# Architecture

```mermaid
sequenceDiagram
    participant User
    participant HUD
    participant Live as Gemini Live
    participant DB as SQLite
    participant Worker
    participant Dive as WisperDive stdio

    User->>HUD: Speak or type a command
    HUD->>Live: PCM while enabled
    Live-->>HUD: Transcript and streamed response
    HUD->>DB: Validate and queue local command
    Worker->>DB: Claim job and renew lease
    Worker->>Dive: Scoped native action under global input lock
    Dive-->>Worker: Tool response
    Worker->>Worker: Check visible application window
    Worker->>DB: Commit verified effect and completion
    Live->>HUD: Ask for actual job status
    HUD->>DB: Read durable progress
    HUD-->>Live: Return status
```

The GUI thread owns SQLite and widgets. Bounded workers coordinate on locks for global input and local writes. File reads and PDF HTTP fetches run off the GUI thread. The scheduler and reminder clock continue when the voice session ends.

```mermaid
sequenceDiagram
    participant Worker
    participant DB as SQLite
    participant Disk
    participant Restart
    Worker->>DB: Commit pending path and digest
    Worker->>Disk: Atomically publish without overwrite
    Note over Worker,Disk: Process exits before verification commit
    Restart->>DB: Reclaim abandoned run
    Restart->>Disk: Compare existing bytes with expected digest
    alt Match
        Restart->>DB: Mark verified and queue remaining work
    else Conflict or ambiguous external state
        Restart->>DB: Block for user review
    end
```

