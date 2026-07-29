from datetime import date

from openpyxl import Workbook, load_workbook

from src.excel_service import ExcelService
from src.inventory_service import InventoryRecord


def record(sku, out):
    return InventoryRecord(sku, "", "MFN", 0 if out else 3, "Q", out)


def make_book(path):
    book = Workbook()
    sheet = book.active
    sheet.title = "断货记录"
    sheet.append(["SKU", "断货起始日期", "结束日期", "本次断货天数", "备注"])
    sheet.append(["active", date(2026, 7, 28), None, '=IF(B2="","",TODAY()-B2+1)', "自动检测"])
    for row in range(3, 60):
        sheet.cell(row, 4).value = f'=IF(B{row}="","",IF(C{row}="",TODAY()-B{row}+1,C{row}-B{row}+1))'
    book.save(path)


def test_preview_and_apply_are_idempotent(tmp_path):
    path = tmp_path / "stockout.xlsx"
    make_book(path)
    service = ExcelService(tmp_path / "backups")
    changes = service.preview(
        path,
        [record("active", True), record("new", True), record("restored", False)],
        date(2026, 7, 29),
    )
    assert [(c.action, c.sku) for c in changes] == [("持续断货", "active"), ("新增断货", "new")]
    backup = service.apply(path, changes, date(2026, 7, 29))
    assert backup.exists()
    book = load_workbook(path, data_only=False)
    sheet = book["断货记录"]
    assert sheet.cell(3, 1).value == "new"
    assert sheet.cell(3, 4).value.startswith("=IF(")
    assert sheet.cell(3, 5).value.startswith("自动检测，更新时间：")
    again = service.preview(path, [record("new", True)], date(2026, 7, 29))
    assert [(c.action, c.sku) for c in again] == [("持续断货", "new")]


def test_apply_compacts_records_after_blank_formula_rows(tmp_path):
    path = tmp_path / "scattered.xlsx"
    make_book(path)
    book = load_workbook(path)
    sheet = book["断货记录"]
    sheet.cell(59, 1).value = "scattered"
    sheet.cell(59, 2).value = date(2026, 7, 28)
    sheet.cell(59, 4).value = '=IF(B59="","",IF(C59="",TODAY()-B59+1,C59-B59+1))'
    book.save(path)
    service = ExcelService(tmp_path / "backups")
    changes = service.preview(path, [record("new", True)], date(2026, 7, 29))
    service.apply(path, changes, date(2026, 7, 29))
    sheet = load_workbook(path, data_only=False)["断货记录"]
    assert sheet.cell(3, 1).value == "scattered"
    assert sheet.cell(4, 1).value == "new"
    assert sheet.cell(59, 1).value is None


def test_apply_repairs_days_formula_for_existing_record(tmp_path):
    path = tmp_path / "formula.xlsx"
    make_book(path)
    book = load_workbook(path)
    sheet = book["断货记录"]
    sheet.cell(2, 4).value = None
    book.save(path)
    service = ExcelService(tmp_path / "backups")
    changes = service.preview(path, [record("active", False)], date(2026, 7, 29))
    service.apply(path, changes, date(2026, 7, 29))
    book = load_workbook(path, data_only=False)
    assert book["断货记录"].cell(2, 4).value == '=IF(B2="","",IF(C2="",TODAY()-B2+1,C2-B2+1))'
    assert book.calculation.calcMode == "auto"
    assert book.calculation.forceFullCalc is True
