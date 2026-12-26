"""冒烟结果汇总与落盘。"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


SECRET_PATTERN = re.compile(
    r"(?i)(JSESSIONID|iebJSid|SESSION|ROUTE-SESSION|yzzzm|home|cookiesession1)\s*=\s*[^;\s]+"
)


@dataclass
class CaseResult:
    system: str
    name: str
    status: str  # PASS / FAIL / SKIP
    detail: str = ""
    seconds: float = 0.0
    write: bool = False


@dataclass
class SmokeReport:
    cases: list[CaseResult] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)

    def add(self, case: CaseResult) -> None:
        self.cases.append(case)
        mark = case.status
        write = " [写]" if case.write else ""
        print(f"[{mark}]{write} {case.system}/{case.name} ({case.seconds:.1f}s) {case.detail}")

    @property
    def passed(self) -> int:
        return sum(1 for item in self.cases if item.status == "PASS")

    @property
    def failed(self) -> int:
        return sum(1 for item in self.cases if item.status == "FAIL")

    @property
    def skipped(self) -> int:
        return sum(1 for item in self.cases if item.status == "SKIP")

    def exit_code(self) -> int:
        return 1 if self.failed else 0

    def write_json(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "meta": self.meta,
            "summary": {
                "pass": self.passed,
                "fail": self.failed,
                "skip": self.skipped,
                "total": len(self.cases),
            },
            "cases": [asdict(item) for item in self.cases],
        }
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def redact(value: object) -> str:
    text = SECRET_PATTERN.sub(lambda match: f"{match.group(1)}=[已隐藏]", str(value or ""))
    return text[:500]
