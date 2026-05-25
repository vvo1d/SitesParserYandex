from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path
from typing import Optional

import openpyxl
from openpyxl.formatting.rule import ColorScaleRule
from openpyxl.styles import (
    Alignment,
    Border,
    Font,
    GradientFill,
    PatternFill,
    Side,
)
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.filters import AutoFilter
from openpyxl.worksheet.worksheet import Worksheet
from loguru import logger

from src.models import Organization

# ─── Color palette ──────────────────────────────────────────────────────────
COLOR_HEADER_BG = "1E3A5F"
COLOR_HEADER_FG = "FFFFFF"
COLOR_ROW_ODD = "F5F8FF"
COLOR_ROW_EVEN = "FFFFFF"
COLOR_YES_SITE = "C6EFCE"   # green tint
COLOR_NO_SITE = "FFCCCC"    # red tint
COLOR_BORDER = "D0D7E3"


def _make_header_fill() -> PatternFill:
    return PatternFill("solid", fgColor=COLOR_HEADER_BG)


def _make_row_fill(idx: int) -> PatternFill:
    color = COLOR_ROW_ODD if idx % 2 == 1 else COLOR_ROW_EVEN
    return PatternFill("solid", fgColor=color)


def _make_thin_border() -> Border:
    side = Side(style="thin", color=COLOR_BORDER)
    return Border(left=side, right=side, top=side, bottom=side)


def _set_column_widths(ws: Worksheet, rows: list[dict]) -> None:
    """Auto-size columns based on content."""
    col_widths: dict[int, int] = {}
    for col_idx, header in enumerate(rows[0].keys(), start=1):
        col_widths[col_idx] = max(len(str(header)), 10)

    for row in rows:
        for col_idx, value in enumerate(row.values(), start=1):
            cell_len = len(str(value)) if value is not None else 0
            col_widths[col_idx] = min(max(col_widths.get(col_idx, 10), cell_len), 60)

    for col_idx, width in col_widths.items():
        ws.column_dimensions[get_column_letter(col_idx)].width = width + 2


class ExcelExporter:
    def __init__(self, output_dir: str = "output") -> None:
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def export(
        self,
        organizations: list[Organization],
        city: str,
        query: Optional[str],
    ) -> Path:
        if not organizations:
            logger.warning("No organizations to export")
            return self.output_dir / "empty.xlsx"

        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        safe_city = city.replace(" ", "_")
        safe_query = f"_{query.replace(' ', '_')}" if query else ""
        filename = f"yandex_maps_{safe_city}{safe_query}_{ts}.xlsx"
        filepath = self.output_dir / filename

        wb = openpyxl.Workbook()
        ws_all = wb.active
        ws_all.title = "Все организации"

        rows = [org.to_dict() for org in organizations]
        self._write_sheet(ws_all, rows)

        # Additional sheets
        with_site = [r for r, o in zip(rows, organizations) if o.has_website]
        without_site = [r for r, o in zip(rows, organizations) if not o.has_website]

        if with_site:
            ws_with = wb.create_sheet("С сайтом")
            self._write_sheet(ws_with, with_site)

        if without_site:
            ws_without = wb.create_sheet("Без сайта")
            self._write_sheet(ws_without, without_site)

        # Stats sheet
        ws_stats = wb.create_sheet("Статистика")
        self._write_stats(ws_stats, organizations, city, query)

        wb.save(filepath)
        logger.info(f"Excel saved: {filepath}")
        return filepath

    def _write_sheet(self, ws: Worksheet, rows: list[dict]) -> None:
        if not rows:
            return

        headers = list(rows[0].keys())

        # ── Header row ────────────────────────────────────────────────────
        header_font = Font(name="Calibri", bold=True, color=COLOR_HEADER_FG, size=11)
        header_alignment = Alignment(horizontal="center", vertical="center", wrap_text=False)
        header_fill = _make_header_fill()
        thin_border = _make_thin_border()

        for col_idx, header in enumerate(headers, start=1):
            cell = ws.cell(row=1, column=col_idx, value=header)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = header_alignment
            cell.border = thin_border

        ws.row_dimensions[1].height = 22

        # ── Data rows ─────────────────────────────────────────────────────
        has_site_col_idx = headers.index("Есть сайт") + 1 if "Есть сайт" in headers else None
        rating_col_idx = headers.index("Рейтинг") + 1 if "Рейтинг" in headers else None

        for row_idx, row_data in enumerate(rows, start=2):
            row_fill = _make_row_fill(row_idx)
            for col_idx, value in enumerate(row_data.values(), start=1):
                cell = ws.cell(row=row_idx, column=col_idx, value=value)
                cell.font = Font(name="Calibri", size=10)
                cell.border = thin_border

                # Color-code the "Есть сайт" column
                if col_idx == has_site_col_idx:
                    if value == "Да":
                        cell.fill = PatternFill("solid", fgColor=COLOR_YES_SITE)
                    else:
                        cell.fill = PatternFill("solid", fgColor=COLOR_NO_SITE)
                    cell.alignment = Alignment(horizontal="center")
                elif col_idx == rating_col_idx and value:
                    try:
                        rating = float(value)
                        cell.number_format = "0.0"
                        cell.alignment = Alignment(horizontal="center")
                        if rating >= 4.5:
                            cell.font = Font(name="Calibri", size=10, color="2E7D32", bold=True)
                        elif rating < 3.0:
                            cell.font = Font(name="Calibri", size=10, color="C62828")
                        cell.fill = row_fill
                    except (ValueError, TypeError):
                        cell.fill = row_fill
                else:
                    cell.fill = row_fill
                    cell.alignment = Alignment(
                        vertical="top",
                        wrap_text=(col_idx in {
                            headers.index("Адрес") + 1 if "Адрес" in headers else -1,
                            headers.index("Описание") + 1 if "Описание" in headers else -1,
                        }),
                    )

        # ── Table formatting ──────────────────────────────────────────────
        _set_column_widths(ws, rows)
        ws.auto_filter.ref = ws.dimensions
        ws.freeze_panes = "A2"

    def _write_stats(
        self,
        ws: Worksheet,
        orgs: list[Organization],
        city: str,
        query: Optional[str],
    ) -> None:
        ws.column_dimensions["A"].width = 30
        ws.column_dimensions["B"].width = 20

        header_font = Font(name="Calibri", bold=True, color=COLOR_HEADER_FG, size=12)
        header_fill = _make_header_fill()
        bold_font = Font(name="Calibri", bold=True, size=11)
        normal_font = Font(name="Calibri", size=11)

        ws.cell(row=1, column=1, value="Параметр").font = header_font
        ws.cell(row=1, column=1).fill = header_fill
        ws.cell(row=1, column=2, value="Значение").font = header_font
        ws.cell(row=1, column=2).fill = header_fill

        with_site = sum(1 for o in orgs if o.has_website)
        without_site = len(orgs) - with_site

        stats = [
            ("Город", city),
            ("Запрос", query or "—"),
            ("Дата парсинга", datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
            ("Всего организаций", len(orgs)),
            ("С сайтом", with_site),
            ("Без сайта", without_site),
            ("% с сайтом", f"{with_site / len(orgs) * 100:.1f}%" if orgs else "0%"),
        ]

        # Ratings
        rated = [o.rating for o in orgs if o.rating is not None]
        if rated:
            stats.append(("Средний рейтинг", f"{sum(rated) / len(rated):.2f}"))
            stats.append(("Мин рейтинг", f"{min(rated):.1f}"))
            stats.append(("Макс рейтинг", f"{max(rated):.1f}"))

        for row_idx, (param, value) in enumerate(stats, start=2):
            ws.cell(row=row_idx, column=1, value=param).font = bold_font
            ws.cell(row=row_idx, column=2, value=value).font = normal_font
