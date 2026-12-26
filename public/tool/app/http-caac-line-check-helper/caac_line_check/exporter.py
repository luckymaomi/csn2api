from __future__ import annotations

import os
from pathlib import Path
from typing import Iterable

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from caac_protocol import line_headers


LEADING_HEADERS = ["序号"]
BUSINESS_HEADERS = line_headers()
BASE_HEADERS = [*LEADING_HEADERS, *BUSINESS_HEADERS]


def build_export_row(index: int, row: dict[str, str]) -> dict[str, str]:
    values = {header: str(row.get(header, "") or "") for header in BUSINESS_HEADERS}
    return {"序号": str(index), **values}


class ResultExporter:
    def __init__(self, output_dir: Path, run_id: str) -> None:
        self.output_dir = output_dir
        self.run_id = run_id
        self.path = self.output_dir / f"菊芳机长年度-{self.run_id}.xlsx"
        self.temp_path = self.output_dir / f".{self.path.name}.tmp.xlsx"
        self.workbook = Workbook()
        self.sheet = self.workbook.active
        self.sheet.title = "机长年度"
        self.sheet.freeze_panes = "A2"
        self.headers = list(BASE_HEADERS)
        self.header_positions = {header: index for index, header in enumerate(self.headers, 1)}
        self._row_count = 0
        self._write_headers(self.headers)

    def _write_headers(self, headers: Iterable[str]) -> None:
        header_fill = PatternFill("solid", fgColor="D9E2F3")
        for header in headers:
            column = self.header_positions[header]
            cell = self.sheet.cell(1, column, header)
            cell.font = Font(bold=True)
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal="center", vertical="center")
            width = max(12, min(36, len(header) + 2))
            self.sheet.column_dimensions[get_column_letter(column)].width = width

    def _save_checkpoint(self) -> None:
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.sheet.auto_filter.ref = f"A1:{get_column_letter(len(self.headers))}{max(1, self.sheet.max_row)}"
        self.workbook.save(self.temp_path)
        os.replace(self.temp_path, self.path)

    def append(self, row: dict[str, str]) -> Path:
        self._row_count += 1
        export_row = build_export_row(self._row_count, row)
        row_index = self.sheet.max_row + 1
        for header, value in export_row.items():
            cell = self.sheet.cell(row_index, self.header_positions[header], value)
            cell.alignment = Alignment(vertical="top", wrap_text=True)
        if self._row_count == 1 or self._row_count % 50 == 0:
            self._save_checkpoint()
        return self.path

    def finalize(self) -> Path:
        self._save_checkpoint()
        return self.path

    def write(self, rows: Iterable[dict[str, str]]) -> Path:
        for row in rows:
            self.append(row)
        return self.finalize()
