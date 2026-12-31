import re
from datetime import datetime

from tzlocal import get_localzone

from .local import LocalState, reminder_time
from .models import State
from .work import Work

ACTIVE = {State.QUEUED, State.RUNNING, State.PAUSED, State.RECOVERING, State.BLOCKED, State.APPROVAL}
NUMBERS = dict(zip(("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"),
                   map(str, range(1, 11)), strict=True))


class Router:
    def __init__(self, work: Work, local: LocalState, demo_urls: list[str] | None = None):
        self.work, self.local = work, local
        self.store = work.store
        self.demo_urls = demo_urls or []

    def status(self) -> str:
        pending = self.store.jobs()
        selected = [job for job in pending if job.state in ACTIVE] or pending[:4]
        lines = []
        for job in selected[:10]:
            count = len(self.store.artifacts(job.id))
            lines.append(f"{job.title} · {job.state} · {job.next_step}" + (f" · {count} verified" if count else ""))
        due = sum(row["fired"] is None for row in self.local.reminders())
        lines.append(f"{due} pending reminder(s).")
        return "\n".join(lines)

    def command(self, text: str, *, spoken: bool = False) -> str | None:
        request = text.strip()
        if spoken and not re.match(r"^sasha(?:\s|[,.:])", request, re.I):
            return None
        request = re.sub(r"^sasha[ ,.:]+", "", request, flags=re.I).strip()
        if not request or len(request) > 2000:
            raise ValueError("Use a command under 2,000 characters.")
        # Compound requests have explicit local branches; file contents never enter this parser.
        common = re.split(r"[.;]\s+while (?:that[’']?s running|that runs)\s*,?\s*|\s+and (?=remind me )",
                          request, flags=re.I)
        return "\n".join(self._single(part.strip()) for part in common if part.strip())

    def _single(self, text: str) -> str:
        command = text.rstrip("?!").strip()
        lower = command.casefold()
        if lower in {"status", "where were we", "how are my jobs going"} or lower.startswith(("how's the pdf", "how’s the pdf")):
            return self.status()
        if lower.startswith("pause ") and "pdf" in lower:
            job = self._active_collection()
            self.work.change(job.id, State.PAUSED)
            return f"Paused {job.title}."
        if "march" in lower and re.search(r"\bonly\b", lower):
            job = self._active_collection()
            self.store.steer(job.id, {**job.payload, "month": "march"})
            return "The PDF job will only take March files from now on. Verified files stay in place."
        if lower.startswith("collect the pdfs") and self.demo_urls:
            self.work.submit("collect", "PDF collection", {
                "urls": self.demo_urls, "folder": "collected", "month": None,
            })
            return "Queued PDF collection."
        if lower.startswith("summarize "):
            path = command[len("summarize "):].strip().strip('"')
            if self.demo_urls and path.casefold().rstrip(".") in {"the sample project notes", "my project notes"}:
                path = "notes.md"
            self.work.submit("notes", "Project notes", {"path": path})
            return "Queued notes summary."
        app = re.fullmatch(r"open (calculator|notepad)\.?", command, re.I)
        if app:
            self.work.submit("open_app", f"Open {app[1].title()}", {"app": app[1].title()})
            return f"Queued opening {app[1].title()}."
        reminder = re.fullmatch(r"remind me (in .+?|at .+?) to (.+)", command, re.I)
        if reminder:
            phrase = re.sub(r"\b(" + "|".join(NUMBERS) + r")\b",
                            lambda match: NUMBERS[match[0].lower()], reminder[1], flags=re.I)
            due = reminder_time(phrase, self.store.clock(), get_localzone())
            self.local.add_reminder(reminder[2], due)
            return f"Reminder saved for {due.strftime('%Y-%m-%d %I:%M %p %Z')}."
        memory = re.fullmatch(r"remember (.+?)\s*=\s*(.+)", command, re.I)
        if memory:
            self.local.remember("", memory[1], memory[2])
            return f"Saved preference {memory[1]}."
        forget = re.fullmatch(r"forget (.+)", command, re.I)
        if forget:
            self.local.forget("", forget[1])
            return "Removed that memory."
        example = re.fullmatch(r"simulate message to ([^:]+):\s*(.+)", command, re.I)
        if example:
            self.work.submit("simulated_message", "Simulated message", {
                "recipient": example[1].strip(), "message": example[2],
            })
            return "Queued simulation for native review."
        raise ValueError("Try 'status', 'open Calculator', 'summarize notes.md', or 'remind me in 2 minutes to review'.")

    def _active_collection(self):
        matches = [job for job in self.store.jobs() if job.kind == "collect" and job.state in
                   {State.QUEUED, State.RUNNING, State.PAUSED}]
        if len(matches) != 1:
            raise ValueError("Exactly one active PDF job is needed for that instruction.")
        return matches[0]

