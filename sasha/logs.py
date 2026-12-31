import json
import logging
import re
from logging.handlers import RotatingFileHandler
from pathlib import Path

SECRETS = re.compile(r"AIza[\w-]{30,}|\bBearer\s+[\w.-]+|\b(?:sk-|ghp_|github_pat_)[\w-]{12,}", re.I)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        fields = {"time": self.formatTime(record), "level": record.levelname,
                  "message": SECRETS.sub("[redacted]", record.getMessage())}
        for key in ("job_id", "error_type"):
            if hasattr(record, key):
                fields[key] = getattr(record, key)
        return json.dumps(fields)


def configure(data_dir: Path) -> None:
    handler = RotatingFileHandler(data_dir / "sasha.log", maxBytes=256_000, backupCount=2, encoding="utf-8")
    handler.setFormatter(JsonFormatter())
    sasha = logging.getLogger("sasha")
    sasha.addHandler(handler)
    sasha.setLevel(logging.INFO)
    sasha.propagate = False

