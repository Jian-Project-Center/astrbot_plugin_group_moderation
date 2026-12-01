# -*- coding: utf-8 -*-
"""审核结果类型。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

ActionName = Literal["pass", "warn", "delete", "mute", "kick"]
JudgeSource = Literal["local", "model", "hybrid", "skip"]


@dataclass
class JudgeResult:
    violate: bool = False
    reason: str = ""
    action: ActionName = "pass"
    source: JudgeSource = "skip"
    matched: list[str] = field(default_factory=list)

    def escalate(self, default_action: ActionName) -> "JudgeResult":
        if self.violate and self.action in ("pass",):
            self.action = default_action if default_action != "pass" else "delete"
        return self
