from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class State(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    PAUSED = "paused"
    BLOCKED = "blocked"
    APPROVAL = "waiting_for_approval"
    RECOVERING = "recovering"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


TRANSITIONS = {
    State.QUEUED: {State.RUNNING, State.PAUSED, State.CANCELLED},
    State.RUNNING: {State.PAUSED, State.BLOCKED, State.APPROVAL, State.RECOVERING,
                    State.SUCCEEDED, State.FAILED, State.CANCELLED},
    State.PAUSED: {State.QUEUED, State.CANCELLED},
    State.BLOCKED: {State.QUEUED, State.SUCCEEDED, State.CANCELLED},
    State.APPROVAL: {State.QUEUED, State.CANCELLED},
    State.RECOVERING: {State.QUEUED, State.BLOCKED, State.SUCCEEDED, State.CANCELLED},
    State.SUCCEEDED: set(),
    State.FAILED: {State.QUEUED, State.CANCELLED},
    State.CANCELLED: set(),
}


class Job(BaseModel):
    id: str
    kind: str
    title: str
    payload: dict[str, Any]
    state: State
    revision: int
    updated: float
    lease_until: float | None
    next_step: str
    result: str | None = None


class ToolArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NoteArgs(ToolArgs):
    path: str = Field(min_length=1, max_length=512)


class CollectArgs(ToolArgs):
    urls: list[str] = Field(min_length=1, max_length=32)
    folder: str
    month: Literal["march"] | None = None


class PageArgs(ToolArgs):
    url: str = Field(min_length=12, max_length=2000)
    folder: str
    month: Literal["march"] | None = None


class OpenArgs(ToolArgs):
    app: Literal["Calculator", "Notepad"]


class MessageArgs(ToolArgs):
    recipient: str = Field(min_length=1, max_length=100)
    message: str = Field(min_length=1, max_length=1000)

