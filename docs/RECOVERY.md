# Recovery

Sasha uses one coordinator per state directory. SQLite records state transitions, heartbeats, checkpoints, and verified artifacts. Startup expires any abandoned running job after acquiring the process lock.

PDF downloads commit a target path and expected digest before writing the final file. The next worker checks the existing file against the digest. A matching download counts as verified. A missing pending download may be fetched again and checked against the original fingerprint. Changed files and unresolved native effects block the job for review.

Reminder claims are transactional and deduplicated across restarts. Due items are processed when the app reopens. If the app exits after claiming a reminder and before the notification appears, the missed item is still visible in the reminders list.

Stop preserves job history and blocks the queue. Enable the queue again from the Jobs tab when ready. Cancellation cannot undo a native effect that already occurred.

