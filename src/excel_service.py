"""断货记录 Excel 的预览、备份和幂等更新。"""

from __future__ import annotations

from copy import copy
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
import shutil
import sys
from typing import Iterable

from openpyxl import load_workbook

from .inventory_service import InventoryRecord


SHEET_NAME = "断货记录"
HEADERS = ("SKU", "断货起始日期", "结束日期", "本次断货天数", "备注")


@dataclass(frozen=True)
class ExcelChange:
    action: str
    sku: str
    detail: str
    source_row: int | None = None


class ExcelServiceError(Exception):
    pass


class ExcelService:
    def __init__(self, backup_dir: Path | None = None) -> None:
        self.backup_dir = backup_dir or self._default_backup_dir()

    @staticmethod
    def _default_backup_dir() -> Path:
        """返回源码运行或 PyInstaller 运行时都可预期的备份目录。"""
        if getattr(sys, "frozen", False):
            return Path(sys.executable).resolve().parent / "backups"
        return Path(__file__).resolve().parents[1] / "backups"

    @staticmethod
    def _today(today: date | None) -> date:
        return today or date.today()

    @staticmethod
    def _active_rows(workbook) -> dict[str, int]:
        sheet = workbook[SHEET_NAME]
        active: dict[str, int] = {}
        for row in ExcelService._record_rows(sheet):
            sku = sheet.cell(row, 1).value
            end_date = sheet.cell(row, 3).value
            if isinstance(sku, str) and sku.strip() and end_date in (None, ""):
                active[sku.strip()] = row
        return active

    @staticmethod
    def _open(path: Path):
        if not path.exists():
            raise ExcelServiceError(f"Excel 文件不存在：{path.name}")
        try:
            workbook = load_workbook(path)
        except Exception as exc:
            raise ExcelServiceError("Excel 文件无法读取，请确认文件未损坏或被占用") from exc
        if SHEET_NAME not in workbook.sheetnames:
            raise ExcelServiceError(f"Excel 中未找到工作表“{SHEET_NAME}”")
        return workbook

    def preview(self, path: Path, records: Iterable[InventoryRecord], today: date | None = None) -> list[ExcelChange]:
        workbook = self._open(path)
        active = self._active_rows(workbook)
        current = self._today(today)
        changes: list[ExcelChange] = []
        seen: set[str] = set()
        for record in records:
            if record.sku in seen:
                continue
            seen.add(record.sku)
            if record.is_out_of_stock is True and record.sku not in active:
                changes.append(ExcelChange("新增断货", record.sku, f"起始日期 {current.isoformat()}"))
            elif record.is_out_of_stock is True and record.sku in active:
                changes.append(ExcelChange("持续断货", record.sku, "保持现有记录", active[record.sku]))
            elif record.is_out_of_stock is False and record.sku in active:
                changes.append(ExcelChange("库存恢复", record.sku, f"结束日期 {current.isoformat()}", active[record.sku]))
        return changes

    @staticmethod
    def _copy_row_style(sheet, source_row: int, target_row: int) -> None:
        for col in range(1, max(sheet.max_column, len(HEADERS)) + 1):
            source = sheet.cell(source_row, col)
            target = sheet.cell(target_row, col)
            if source.has_style:
                target._style = copy(source._style)
            target.number_format = source.number_format
            target.alignment = copy(source.alignment)
            target.protection = copy(source.protection)
        if source_row in sheet.row_dimensions:
            sheet.row_dimensions[target_row].height = sheet.row_dimensions[source_row].height

    @staticmethod
    def _days_formula(row: int) -> str:
        return f'=IF(B{row}="","",IF(C{row}="",TODAY()-B{row}+1,C{row}-B{row}+1))'

    @staticmethod
    def _record_rows(sheet) -> list[int]:
        """只把 A 列有 SKU 的行视为真实记录，忽略空白行中的预置公式。"""
        records = []
        for row in range(ExcelService._header_row(sheet) + 1, sheet.max_row + 1):
            sku = sheet.cell(row, 1).value
            if isinstance(sku, str) and sku.strip() and sku.strip() != "SKU":
                records.append(row)
        return records

    @staticmethod
    def _header_row(sheet) -> int:
        """兼容首行标题和首行即表头的两种断货记录模板。"""
        for row in range(1, min(sheet.max_row, 20) + 1):
            if str(sheet.cell(row, 1).value or "").strip() == "SKU":
                return row
        raise ExcelServiceError("Excel 中未找到“SKU”表头")

    @classmethod
    def _compact_records(cls, sheet) -> int:
        """将分散在预留空行后的历史记录移动至连续行，并返回最后记录行。"""
        records = cls._record_rows(sheet)
        target_row = cls._header_row(sheet) + 1
        for source_row in records:
            if source_row != target_row:
                cls._copy_row_style(sheet, source_row, target_row)
                for col in range(1, len(HEADERS) + 1):
                    sheet.cell(target_row, col).value = sheet.cell(source_row, col).value
                # D 列公式必须引用移动后的行号。
                sheet.cell(target_row, 4).value = cls._days_formula(target_row)
                for col in range(1, len(HEADERS) + 1):
                    sheet.cell(source_row, col).value = None
            target_row += 1
        return target_row - 1

    @classmethod
    def _repair_days_formulas(cls, sheet) -> None:
        """确保每一条真实断货记录都有可自动计算的天数公式。"""
        for row in cls._record_rows(sheet):
            sheet.cell(row, 4).value = cls._days_formula(row)

    @staticmethod
    def _operation_remark(timestamp: str) -> str:
        return f"自动检测，更新时间：{timestamp}"

    def apply(self, path: Path, changes: Iterable[ExcelChange], today: date | None = None) -> Path:
        changes = list(changes)
        actionable = [change for change in changes if change.action in ("新增断货", "库存恢复")]
        if not actionable:
            raise ExcelServiceError("没有可写入的 Excel 变更")
        workbook = self._open(path)
        sheet = workbook[SHEET_NAME]
        current = self._today(today)
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup_path = self.backup_dir / f"{path.stem}-{timestamp}{path.suffix}"
        shutil.copy2(path, backup_path)
        last_record_row = self._compact_records(sheet)
        active = self._active_rows(workbook)
        operation_time = datetime.now().strftime("%Y/%m/%d %H:%M")
        for change in actionable:
            if change.action == "新增断货":
                row = last_record_row + 1
                self._copy_row_style(sheet, max(self._header_row(sheet), row - 1), row)
                sheet.cell(row, 1).value = change.sku
                sheet.cell(row, 2).value = current
                sheet.cell(row, 3).value = None
                sheet.cell(row, 4).value = self._days_formula(row)
                sheet.cell(row, 5).value = self._operation_remark(operation_time)
                active[change.sku] = row
                last_record_row = row
            elif change.action == "库存恢复" and change.sku in active:
                row = active[change.sku]
                sheet.cell(row, 3).value = current
                sheet.cell(row, 5).value = self._operation_remark(operation_time)
        self._repair_days_formulas(sheet)
        workbook.calculation.calcMode = "auto"
        workbook.calculation.fullCalcOnLoad = True
        workbook.calculation.forceFullCalc = True
        try:
            workbook.save(path)
        except Exception as exc:
            raise ExcelServiceError("Excel 写入失败，请确认文件未被其他程序占用") from exc
        return backup_path
