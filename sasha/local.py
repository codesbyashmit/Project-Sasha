import re
from datetime import datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

from .logs import SECRETS
from .store import Store


class LocalState:
    def __init__(self, store: Store):
        self.store = store

    def add_reminder(self, text: str, due: datetime) -> str:
        if due.tzinfo is None or not text.strip() or len(text) > 1000:
            raise ValueError("Use a timezone-aware date and a reminder under 1,000 characters.")
        reminder_id = str(uuid4())
        self.store.db.execute(
            "INSERT INTO reminders VALUES (?,?,?,?,?,NULL)",
            (reminder_id, text.strip(), due.timestamp(), str(due.tzinfo), self.store.clock()),
        )
        return reminder_id

    def reminders(self) -> list:
        return self.store.db.execute("SELECT * FROM reminders ORDER BY due DESC LIMIT 100").fetchall()

    def claim_due(self) -> list:
        # Atomically claim tray notifications. A crash after claiming can lose the popup;
        # the reminder remains visible as due in the list.
        now = self.store.clock()
        with self.store.write():
            rows = self.store.db.execute(
                "SELECT * FROM reminders WHERE fired IS NULL AND due<=? ORDER BY due LIMIT 10", (now,)
            ).fetchall()
            self.store.db.executemany("UPDATE reminders SET fired=? WHERE id=?", [(now, row["id"]) for row in rows])
        return rows

    def remember(self, project: str, key: str, value: str) -> None:
        project, key = project.strip().casefold(), key.strip().casefold()
        value = value.strip()
        if not key or not value or len(project) > 100 or len(key) > 100 or len(value) > 1000:
            raise ValueError("Memory keys and projects must be short, and values must be under 1,000 characters.")
        if re.search(r"password|secret|api.?key|token|credit.?card", key, re.I) or re.search(
            r"AIza[\w-]{30,}|\bBearer\s+[\w.-]+|\b(?:sk-|ghp_|github_pat_)[\w-]{12,}", value, re.I
        ):
            raise ValueError("Keep credentials out of memory.")
        self.store.db.execute(
            "INSERT OR REPLACE INTO memories VALUES (?,?,?,?,?)",
            (project, key, value, self.store.clock(), "explicit user edit"),
        )

    def forget(self, project: str, key: str) -> None:
        self.store.db.execute("DELETE FROM memories WHERE project=? AND key=?",
                              (project.strip().casefold(), key.strip().casefold()))

    def memories(self, project: str) -> list:
        return self.store.db.execute(
            "SELECT * FROM memories WHERE project=? ORDER BY updated DESC LIMIT 100",
            (project.strip().casefold(),),
        ).fetchall()

    def preference(self, project: str, key: str) -> str | None:
        scope = project.strip().casefold()
        row = self.store.db.execute(
            "SELECT value FROM memories WHERE key=? AND project IN ('',?) "
            "ORDER BY (project=?) DESC LIMIT 1", (key.strip().casefold(), scope, scope),
        ).fetchone()
        return row["value"] if row is not None else None

    def clear_project(self, project: str) -> None:
        if not project.strip():
            raise ValueError("Select a project to clear.")
        self.store.db.execute("DELETE FROM memories WHERE project=?", (project.strip().casefold(),))

    def remember_turn(self, role: str, text: str) -> None:
        if not text.strip():
            return
        with self.store.write():
            self.store.db.execute("INSERT INTO conversation_messages(role,text,time) VALUES (?,?,?)",
                                  (role, SECRETS.sub("[redacted]", text)[:1000], self.store.clock()))
            self.store.db.execute(
                "DELETE FROM conversation_messages WHERE seq NOT IN "
                "(SELECT seq FROM conversation_messages ORDER BY seq DESC LIMIT 40)"
            )

    def recent_turns(self) -> list:
        return self.store.db.execute("SELECT role,text FROM conversation_messages ORDER BY seq LIMIT 40").fetchall()

    def forget_conversation(self) -> None:
        self.store.db.execute("DELETE FROM conversation_messages")


def reminder_time(phrase: str, now: float, zone: ZoneInfo) -> datetime:
    local = datetime.fromtimestamp(now, zone)
    relative = re.fullmatch(r"in (\d{1,3}) (minutes?|hours?)", phrase, re.I)
    if relative:
        amount = int(relative[1])
        delta = timedelta(hours=amount) if relative[2].lower().startswith("hour") else timedelta(minutes=amount)
        return datetime.fromtimestamp(now + delta.total_seconds(), zone)
    absolute = re.fullmatch(r"at (\d{1,2})(?::(\d{2}))?\s*(am|pm)?", phrase, re.I)
    if absolute and 1 <= int(absolute[1]) <= 12 and int(absolute[2] or 0) < 60:
        base_hour = int(absolute[1]) % 12
        meridiem = (absolute[3] or "").lower()
        hours = {"am": [base_hour], "pm": [base_hour + 12]}.get(meridiem, [base_hour, base_hour + 12])
        upcoming = []
        for hour in hours:
            at_time = local.replace(hour=hour, minute=int(absolute[2] or 0), second=0, microsecond=0, fold=0)
            upcoming.append(at_time if at_time.timestamp() > now else at_time + timedelta(days=1))
        target = min(upcoming, key=datetime.timestamp)
        alternate = target.replace(fold=1)
        if alternate.utcoffset() != target.utcoffset():
            raise ValueError("That local time falls in a clock change. Use a relative reminder.")
        return target
    raise ValueError("Use a time such as 'in 2 minutes' or 'at 4 pm'.")
