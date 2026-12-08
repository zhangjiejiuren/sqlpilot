

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any


from app.models.session import Turn


@dataclass
class TurnState:


    question: str
    user_id: int
    role: str
    session_id: str | None = None
    tables: list[str] = field(default_factory=list)
    column_count: int = 0
    schema_text: str = ""
    sql: str = ""
    attempt: int = 1
    result: dict[str, Any] | None = None
    error_history: list[dict[str, Any]] = field(default_factory=list)
    attribution: dict[str, Any] | None = None
    answer: str = ""
    started_at: float = field(default_factory=time.perf_counter)

    def add_error(self, attempt: int, error_raw: str, error_type: str) -> None:

        error_information_all={
            "attempt":attempt,
            "error_raw":error_raw,
            "error_type":error_type
        }
        self.error_history.append(error_information_all)


    def elapsed_ms(self) -> int:

        return int((time.perf_counter()-self.started_at)*1000)

    def to_turn_row(self) -> Turn:

        ORM_obj=Turn(session_id=self.session_id,question=self.question,answer=self.answer,attempts=self.attempt,elapsed_ms=self.elapsed_ms())
        return ORM_obj
