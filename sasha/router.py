import re

from tzlocal import get_localzone

from .local import LocalState, reminder_time
from .models import State
from .work import COLLECTIONS, Work

ACTIVE = {State.QUEUED, State.RUNNING, State.PAUSED, State.RECOVERING, State.BLOCKED, State.APPROVAL}
NUMBERS = dict(zip(("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"),
                   map(str, range(1, 11)), strict=True))


class Router:
    def __init__(self, work: Work, local: LocalState, demo_urls: list[str] | None = None):
        self.work, self.local = work, local
        self.store = work.store
        self.demo_urls = demo_urls or []
        self.project = ""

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
        common = re.split(r"[,.;]?\s+while (?:that[’']s running|that is running|that runs)\s*,?\s*|\s+and (?=remind me )",
                          request, flags=re.I)
        results = []
        for part in common:
            if not part.strip():
                continue
            try:
                results.append(self._single(part.strip()))
            except ValueError as exc:
                if len(common) == 1:
                    raise
                results.append(str(exc))
        return "\n".join(results)

    def _single(self, text: str) -> str:
        command = text.rstrip("?!").strip()
        lower = command.casefold()
        page = re.fullmatch(r"collect (?:the )?pdfs from (https?://[^\s]+)", command, re.I)
        if page:
            self.work.submit("collect_page", "PDF collection", {"url": page[1], "folder": "collected"})
            return "Queued isolated PDF link discovery."
        routine = re.fullmatch(r"teach phrase (.+?)\s*=>\s*(.+)", command, re.I)
        if routine:
            if not self._routine_allowed(routine[2]):
                raise ValueError("A phrase can open Calculator or Notepad, or summarize one notes file.")
            self.local.remember(self.project, "phrase: " + routine[1], routine[2])
            return f"Saved phrase “{routine[1]}”."
        if lower in {"status", "where were we", "how are my jobs going", "pick up where we left off"} or lower.startswith(("how's the pdf", "how’s the pdf")):
            return self.status()
        change = re.fullmatch(r"(pause|resume|cancel) (?:the |this )?(pdf job|notes job|job)\.?", lower)
        if change:
            return self._change_job(change[1], change[2])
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
            self.local.remember(self.project, memory[1], memory[2])
            return f"Saved preference {memory[1]}."
        forget = re.fullmatch(r"forget (.+)", command, re.I)
        if forget:
            self.local.forget(self.project, forget[1])
            return "Removed that memory."
        example = re.fullmatch(r"simulate message to ([^:]+):\s*(.+)", command, re.I)
        if example:
            self.work.submit("simulated_message", "Simulated message", {
                "recipient": example[1].strip(), "message": example[2],
            })
            return "Queued simulation for native review."
        saved = self.local.preference(self.project, "phrase: " + lower.rstrip("."))
        if saved and self._routine_allowed(saved):
            return self._single(saved)
        raise ValueError("Try 'status', 'open Calculator', 'summarize notes.md', or 'remind me in 2 minutes to review'.")

    @staticmethod
    def _routine_allowed(command: str) -> bool:
        return bool(re.fullmatch(r"open (?:calculator|notepad)\.?|summarize [^\r\n;]{1,512}", command, re.I))

    def _active_collection(self):
        matches = [job for job in self.store.jobs() if job.kind in COLLECTIONS and job.state in
                   {State.QUEUED, State.RUNNING, State.PAUSED}]
        if len(matches) != 1:
            raise ValueError("Exactly one active PDF job is needed for that instruction.")
        return matches[0]

    def _change_job(self, action: str, selection: str) -> str:
        state, candidates = {
            "pause": (State.PAUSED, [State.QUEUED, State.RUNNING]),
            "resume": (State.QUEUED, [State.PAUSED, State.BLOCKED]),
            "cancel": (State.CANCELLED, list(ACTIVE)),
        }[action]
        kinds = {"pdf job": COLLECTIONS, "notes job": {"notes"}}.get(selection)
        matches = [job for prior in candidates for job in self.store.jobs(prior)
                   if kinds is None or job.kind in kinds]
        if len(matches) != 1:
            raise ValueError(f"Choose one job to {action} in the Jobs panel.")
        job = matches[0]
        self.work.change(job.id, state)
        return f"{job.title} is {state}."
