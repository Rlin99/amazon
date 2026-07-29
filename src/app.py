"""PySide6 桌面入口。"""

from __future__ import annotations

from datetime import datetime
import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QMainWindow, QMessageBox, QPlainTextEdit, QPushButton, QStackedWidget,
    QScrollArea, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from .amazon_client import AmazonClient, AmazonClientError, NetworkError, RateLimitedError, SessionInvalidError
from .curl_importer import CurlImportError, extract_credentials
from .excel_service import ExcelService, ExcelServiceError
from .inventory_service import parse_listings
from .logging_utils import configure_logging
from .session_service import SessionService


STATUS_COLORS = {
    "未检查": ("#8E8E93", "#F2F2F7", "#1D1D1F"),
    "验证中": ("#0071E3", "#EEF6FF", "#0066CC"),
    "已登录（只读）": ("#34C759", "#EFFAF2", "#1D7A38"),
    "Cookie 或 Token 已失效": ("#FF3B30", "#FFF2F1", "#B42318"),
    "接口异常": ("#FF3B30", "#FFF2F1", "#B42318"),
}


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Amazon 缺货记录工具")
        self.resize(1180, 820)
        self.setMinimumSize(900, 680)
        self.logger = configure_logging()
        self.session = SessionService()
        self.client: AmazonClient | None = None
        self.excel_service = ExcelService()
        self.excel_path: Path | None = None
        self.last_listings: list[dict] = []
        self.pending_changes = []

        root = QWidget()
        root.setObjectName("root")
        page = QVBoxLayout(root)
        page.setContentsMargins(0, 0, 0, 0)
        page.setSpacing(0)
        self.setCentralWidget(root)
        self._build_navigation(page)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(32, 30, 32, 32)
        content_layout.setSpacing(20)
        self._build_hero(content_layout)
        self._build_connection(content_layout)
        self._build_metrics(content_layout)
        self._build_inventory(content_layout)
        self._build_excel(content_layout)
        scroll = QScrollArea()
        scroll.setObjectName("pageScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(content)
        page.addWidget(scroll, 1)
        self._apply_styles()
        self.set_status("未检查")
        self.query.setEnabled(False)

    def _build_navigation(self, page: QVBoxLayout) -> None:
        nav = QFrame()
        nav.setObjectName("nav")
        nav.setFixedHeight(56)
        row = QHBoxLayout(nav)
        row.setContentsMargins(32, 10, 32, 10)
        brand = QLabel("Amazon 缺货记录")
        brand.setObjectName("brand")
        row.addWidget(brand)
        row.addStretch()
        self.nav_status = QLabel()
        self.nav_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.nav_status.setMinimumWidth(112)
        row.addWidget(self.nav_status)
        page.addWidget(nav)

    def _build_hero(self, layout: QVBoxLayout) -> None:
        hero = QFrame()
        hero.setObjectName("hero")
        row = QHBoxLayout(hero)
        row.setContentsMargins(0, 4, 0, 4)
        copy = QVBoxLayout()
        copy.setSpacing(7)
        title = QLabel("库存，一眼可见。")
        title.setObjectName("heroTitle")
        subtitle = QLabel("连接 Amazon、查询 SKU，并将缺货变化安全写入本地 Excel。")
        subtitle.setObjectName("heroSubtitle")
        copy.addWidget(title)
        copy.addWidget(subtitle)
        row.addLayout(copy)
        row.addStretch()
        self.hero_state = QLabel("等待连接")
        self.hero_state.setObjectName("heroState")
        row.addWidget(self.hero_state, alignment=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(hero)

    def _build_connection(self, layout: QVBoxLayout) -> None:
        self.connection_card = QFrame()
        self.connection_card.setObjectName("card")
        card = QVBoxLayout(self.connection_card)
        card.setContentsMargins(24, 22, 24, 20)
        card.setSpacing(12)
        header = QHBoxLayout()
        title = QLabel("连接 Amazon")
        title.setObjectName("cardTitle")
        self.connection_hint = QLabel("步骤 1 / 3")
        self.connection_hint.setObjectName("stepPill")
        header.addWidget(title)
        header.addStretch()
        header.addWidget(self.connection_hint)
        card.addLayout(header)
        hint = QLabel("在 Seller Central 的 Network 面板中，对库存请求选择“复制为 cURL”。工具只在内存中解析会话，关闭窗口后自动清除。")
        hint.setObjectName("secondaryText")
        hint.setWordWrap(True)
        card.addWidget(hint)
        self.curl_input = QPlainTextEdit()
        self.curl_input.setPlaceholderText("粘贴完整 cURL 请求（以 curl 开头）")
        self.curl_input.setFixedHeight(82)
        self.curl_input.setAccessibleName("Amazon cURL 请求")
        card.addWidget(self.curl_input)
        actions = QHBoxLayout()
        self.verify = QPushButton("导入并验证")
        self.verify.setObjectName("primaryButton")
        self.clear = QPushButton("清空")
        self.clear.setObjectName("textButton")
        self.clear.setFixedWidth(58)
        self.verify.clicked.connect(self.import_and_verify_session)
        self.clear.clicked.connect(self.clear_session)
        actions.addWidget(self.verify)
        actions.addWidget(self.clear)
        actions.addStretch()
        card.addLayout(actions)
        layout.addWidget(self.connection_card)

        self.connection_success = QFrame()
        self.connection_success.setObjectName("connectionSuccess")
        success_row = QHBoxLayout(self.connection_success)
        success_row.setContentsMargins(18, 14, 18, 14)
        success_title = QLabel("Amazon 已连接")
        success_title.setObjectName("successTitle")
        success_text = QLabel("本次会话为只读模式；关闭工具后自动清除。")
        success_text.setObjectName("successText")
        success_row.addWidget(success_title)
        success_row.addWidget(success_text)
        success_row.addStretch()
        layout.addWidget(self.connection_success)
        self.connection_success.hide()

    def _build_metrics(self, layout: QVBoxLayout) -> None:
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(14)
        self.metrics: dict[str, QLabel] = {}
        specs = [
            ("matched", "匹配 SKU", "—", "当前查询结果"),
            ("out", "缺货 SKU", "—", "库存为 0"),
            ("normal", "正常库存", "—", "可售库存大于 0"),
            ("synced", "最近查询", "未查询", "查询后自动更新"),
        ]
        for column, (key, label, initial, caption) in enumerate(specs):
            card = QFrame()
            card.setObjectName("metricCard")
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(18, 16, 18, 16)
            card_layout.setSpacing(4)
            name = QLabel(label)
            name.setObjectName("metricLabel")
            value = QLabel(initial)
            value.setObjectName("metricValue")
            detail = QLabel(caption)
            detail.setObjectName("metricDetail")
            card_layout.addWidget(name)
            card_layout.addWidget(value)
            card_layout.addWidget(detail)
            self.metrics[key] = value
            grid.addWidget(card, 0, column)
            grid.setColumnStretch(column, 1)
        layout.addLayout(grid)

    def _build_inventory(self, layout: QVBoxLayout) -> None:
        card = QFrame()
        card.setObjectName("card")
        box = QVBoxLayout(card)
        box.setContentsMargins(24, 22, 24, 24)
        box.setSpacing(14)
        header = QHBoxLayout()
        title = QLabel("库存查询")
        title.setObjectName("cardTitle")
        self.inventory_hint = QLabel("步骤 2 / 3")
        self.inventory_hint.setObjectName("stepPill")
        header.addWidget(title)
        header.addStretch()
        header.addWidget(self.inventory_hint)
        box.addLayout(header)
        toolbar = QHBoxLayout()
        self.term = QLineEdit()
        self.term.setPlaceholderText("搜索 SKU 或模糊关键词")
        self.term.setClearButtonEnabled(True)
        self.term.returnPressed.connect(self.query_listings)
        self.query = QPushButton("查询库存")
        self.query.setObjectName("primaryButton")
        self.query.clicked.connect(self.query_listings)
        toolbar.addWidget(self.term, 1)
        toolbar.addWidget(self.query)
        box.addLayout(toolbar)

        self.result_stack = QStackedWidget()
        self.empty_state = QLabel("登录后输入 SKU 或关键词，即可查看库存结果。")
        self.empty_state.setObjectName("emptyState")
        self.empty_state.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["SKU", "ASIN", "履约方式", "库存", "库存状态", "状态"])
        self.table.setMinimumHeight(270)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(False)
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.result_stack.addWidget(self.empty_state)
        self.result_stack.addWidget(self.table)
        box.addWidget(self.result_stack)
        layout.addWidget(card, 1)

    def _build_excel(self, layout: QVBoxLayout) -> None:
        card = QFrame()
        card.setObjectName("card")
        box = QVBoxLayout(card)
        box.setContentsMargins(24, 22, 24, 20)
        box.setSpacing(13)
        header = QHBoxLayout()
        title = QLabel("断货记录 Excel")
        title.setObjectName("cardTitle")
        self.excel_hint = QLabel("步骤 3 / 3")
        self.excel_hint.setObjectName("stepPill")
        header.addWidget(title)
        header.addStretch()
        header.addWidget(self.excel_hint)
        box.addLayout(header)
        row = QHBoxLayout()
        self.choose_excel = QPushButton("选择 Excel 文件")
        self.choose_excel.clicked.connect(self.choose_excel_file)
        self.excel_label = QLabel("尚未选择文件")
        self.excel_label.setObjectName("secondaryText")
        row.addWidget(self.choose_excel)
        row.addWidget(self.excel_label)
        row.addStretch()
        self.preview = QPushButton("预览变更")
        self.update = QPushButton("确认更新 Excel")
        self.update.setObjectName("primaryButton")
        self.preview.clicked.connect(self.preview_excel_changes)
        self.update.clicked.connect(self.update_excel)
        self.preview.setEnabled(False)
        self.update.setEnabled(False)
        row.addWidget(self.preview)
        row.addWidget(self.update)
        box.addLayout(row)
        layout.addWidget(card)

    def _apply_styles(self) -> None:
        self.setStyleSheet("""
            QWidget#root { background: #F5F5F7; font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", "Segoe UI", sans-serif; color: #1D1D1F; }
            QScrollArea#pageScroll { border: 0; background: #F5F5F7; }
            QFrame#nav { background: #1D1D1F; }
            QLabel#brand { color: #FFFFFF; font-size: 17px; font-weight: 600; }
            QFrame#card, QFrame#metricCard { background: #FFFFFF; border: 1px solid rgba(0, 0, 0, .08); border-radius: 12px; }
            QFrame#connectionSuccess { background: #EFFAF2; border: 1px solid #B9EBC7; border-radius: 12px; }
            QLabel#successTitle { color: #1D7A38; font-size: 15px; font-weight: 700; }
            QLabel#successText { color: rgba(29, 122, 56, .82); font-size: 13px; }
            QLabel#heroTitle { color: #1D1D1F; font-size: 38px; font-weight: 600; }
            QLabel#heroSubtitle { color: rgba(0, 0, 0, .60); font-size: 16px; }
            QLabel#heroState { color: #0066CC; background: #EEF6FF; border-radius: 980px; padding: 7px 12px; font-size: 13px; font-weight: 600; }
            QLabel#cardTitle { color: #1D1D1F; font-size: 21px; font-weight: 700; }
            QLabel#secondaryText { color: rgba(0, 0, 0, .60); font-size: 14px; }
            QLabel#stepPill { color: #0066CC; background: #EEF6FF; border-radius: 980px; padding: 4px 9px; font-size: 12px; font-weight: 600; }
            QLabel#metricLabel { color: rgba(0, 0, 0, .60); font-size: 14px; }
            QLabel#metricValue { color: #1D1D1F; font-size: 30px; font-weight: 600; }
            QLabel#metricDetail { color: rgba(0, 0, 0, .48); font-size: 12px; }
            QLabel#emptyState { color: rgba(0, 0, 0, .48); background: #FAFAFB; border: 1px dashed rgba(0, 0, 0, .14); border-radius: 10px; font-size: 15px; }
            QLineEdit, QPlainTextEdit { background: #FFFFFF; border: 1px solid rgba(0, 0, 0, .16); border-radius: 8px; padding: 10px 12px; font-size: 14px; selection-background-color: #0071E3; }
            QLineEdit { min-height: 20px; }
            QLineEdit:focus, QPlainTextEdit:focus { border: 2px solid #0071E3; }
            QPushButton { min-height: 22px; padding: 8px 16px; color: #0066CC; background: #FFFFFF; border: 1px solid #0071E3; border-radius: 980px; font-size: 14px; font-weight: 500; }
            QPushButton:hover { background: #EEF6FF; }
            QPushButton:pressed { background: #DCEEFF; }
            QPushButton:disabled { color: rgba(0, 0, 0, .30); border-color: rgba(0, 0, 0, .10); background: #F5F5F7; }
            QPushButton#primaryButton { color: #FFFFFF; background: #0071E3; border-color: #0071E3; font-weight: 600; }
            QPushButton#primaryButton:hover { background: #0066CC; border-color: #0066CC; }
            QPushButton#primaryButton:pressed { background: #005BB5; border-color: #005BB5; }
            QPushButton#primaryButton:disabled { color: rgba(0, 0, 0, .30); border-color: #E5E5EA; background: #E5E5EA; }
            QPushButton#textButton { padding: 5px 6px; min-height: 18px; background: transparent; border-color: transparent; color: rgba(0, 0, 0, .60); }
            QPushButton#textButton:hover { color: #0066CC; background: #EEF6FF; }
            QTableWidget { background: #FFFFFF; border: 1px solid rgba(0, 0, 0, .10); border-radius: 10px; font-size: 14px; }
            QHeaderView::section { height: 38px; background: #F5F5F7; color: rgba(0, 0, 0, .60); border: 0; border-bottom: 1px solid rgba(0, 0, 0, .10); padding: 0 12px; font-size: 12px; font-weight: 600; }
            QTableWidget::item { padding: 0 12px; border-bottom: 1px solid rgba(0, 0, 0, .07); }
        """)

    def set_status(self, state: str) -> None:
        color, background, text_color = STATUS_COLORS[state]
        self.nav_status.setText(f"●  {state}")
        self.nav_status.setStyleSheet(
            f"color: {text_color}; background: {background}; border-radius: 980px; padding: 6px 10px; font-size: 12px; font-weight: 600;"
        )
        hero_text = "Amazon 已连接" if state == "已登录（只读）" else state
        self.hero_state.setText(hero_text)
        self.hero_state.setStyleSheet(
            f"color: {text_color}; background: {background}; border-radius: 980px; padding: 7px 12px; font-size: 13px; font-weight: 600;"
        )

    def import_and_verify_session(self) -> None:
        try:
            cookie, token = extract_credentials(self.curl_input.toPlainText())
        except CurlImportError as exc:
            self.curl_input.clear()
            QMessageBox.warning(self, "导入失败", str(exc))
            return
        self.curl_input.clear()
        if not self.session.set_credentials(cookie, token):
            self.set_status("未检查")
            QMessageBox.warning(self, "导入失败", "cURL 中的会话信息不完整")
            return
        self.set_status("验证中")
        self.verify.setEnabled(False)
        try:
            self.client = AmazonClient(self.session.credentials)
            self.client.verify_session()
        except SessionInvalidError as exc:
            self.logger.warning("会话验证失败：%s", exc)
            self._reset_invalid_session("Cookie 或 Token 已失效")
            return
        except (NetworkError, RateLimitedError) as exc:
            self.logger.warning("会话验证异常：%s", exc)
            self._reset_invalid_session("接口异常")
            return
        except AmazonClientError as exc:
            self.logger.warning("会话验证失败：%s", exc)
            self._reset_invalid_session("接口异常")
            return
        self.set_status("已登录（只读）")
        self.query.setEnabled(True)
        self.connection_card.hide()
        self.connection_success.show()
        self.inventory_hint.setText("步骤 2 / 3 · 已解锁")

    def _reset_invalid_session(self, state: str) -> None:
        self.session.clear()
        self.client = None
        self.query.setEnabled(False)
        self.verify.setEnabled(True)
        self.set_status(state)

    def clear_session(self) -> None:
        self.session.clear()
        self.client = None
        self.curl_input.clear()
        self.set_status("未检查")
        self.query.setEnabled(False)
        self.table.setRowCount(0)
        self.result_stack.setCurrentWidget(self.empty_state)
        self.last_listings = []
        self.pending_changes = []
        self.metrics["matched"].setText("—")
        self.metrics["out"].setText("—")
        self.metrics["normal"].setText("—")
        self.metrics["synced"].setText("未查询")
        self.refresh_excel_buttons()

    def choose_excel_file(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(self, "选择断货记录 Excel", "", "Excel 文件 (*.xlsx *.xlsm)")
        if not filename:
            return
        self.excel_path = Path(filename)
        self.excel_label.setText(self.excel_path.name)
        self.refresh_excel_buttons()

    def refresh_excel_buttons(self) -> None:
        self.preview.setEnabled(bool(self.excel_path and self.last_listings))
        self.update.setEnabled(any(change.action in ("新增断货", "库存恢复") for change in self.pending_changes))

    def preview_excel_changes(self) -> None:
        if not self.excel_path:
            return
        try:
            self.pending_changes = self.excel_service.preview(self.excel_path, parse_listings(self.last_listings))
        except ExcelServiceError as exc:
            QMessageBox.warning(self, "Excel 预览失败", str(exc))
            return
        if not self.pending_changes:
            self.update.setEnabled(False)
            QMessageBox.information(self, "Excel 预览", "没有需要更新的断货记录。")
            return
        dialog = QMessageBox(self)
        dialog.setWindowTitle("Excel 变更预览")
        dialog.setText("\n".join(f"{change.action}：{change.sku}（{change.detail}）" for change in self.pending_changes))
        dialog.exec()
        self.update.setEnabled(any(change.action in ("新增断货", "库存恢复") for change in self.pending_changes))

    def update_excel(self) -> None:
        if not self.excel_path or not any(change.action in ("新增断货", "库存恢复") for change in self.pending_changes):
            return
        if QMessageBox.question(self, "确认更新", "确认备份并更新 Excel 吗？") != QMessageBox.StandardButton.Yes:
            return
        try:
            backup = self.excel_service.apply(self.excel_path, self.pending_changes)
        except ExcelServiceError as exc:
            QMessageBox.critical(self, "Excel 更新失败", str(exc))
            return
        self.pending_changes = []
        self.update.setEnabled(False)
        QMessageBox.information(self, "更新完成", f"Excel 已更新。\n备份文件：{backup.name}")

    def _status_pill(self, text: str, color: str, background: str) -> QLabel:
        label = QLabel(text)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setStyleSheet(
            f"color: {color}; background: {background}; border-radius: 980px; padding: 5px 9px; font-size: 12px; font-weight: 600;"
        )
        return label

    def query_listings(self) -> None:
        if not self.client:
            return
        term = self.term.text().strip()
        if not term:
            QMessageBox.information(self, "请输入查询内容", "请输入 SKU 或模糊关键词后再查询。")
            self.term.setFocus()
            return
        self.query.setEnabled(False)
        self.query.setText("查询中…")
        try:
            listings = self.client.query_listings(term)
        except AmazonClientError as exc:
            self.logger.warning("查询失败：%s", exc)
            QMessageBox.warning(self, "查询失败", str(exc))
            return
        finally:
            self.query.setEnabled(True)
            self.query.setText("查询库存")
        self.last_listings = listings
        self.pending_changes = []
        self.table.setRowCount(len(listings))
        out_count = 0
        normal_count = 0
        for row, listing in enumerate(listings):
            core = listing.get("coreListingFields") or {}
            availability = listing.get("availability") or {}
            quantity = availability.get("quantity")
            is_out = availability.get("isQuantityInfinite") is not True and quantity == 0
            is_known = isinstance(quantity, (int, float)) and not isinstance(quantity, bool)
            if is_out:
                out_count += 1
            elif is_known:
                normal_count += 1
            values = [
                core.get("sku", ""), core.get("asin", ""), core.get("fulfillmentChannel", ""),
                quantity if is_known else "库存未知", availability.get("inventoryAvailability", ""),
            ]
            for col, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                if col == 3:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                if is_out:
                    item.setBackground(QColor("#FFF2F1"))
                self.table.setItem(row, col, item)
            if is_out:
                state = self._status_pill("缺货", "#B42318", "#FFF2F1")
            elif is_known:
                state = self._status_pill("正常", "#1D7A38", "#EFFAF2")
            else:
                state = self._status_pill("库存未知", "#8A5B00", "#FFF8EB")
            self.table.setCellWidget(row, 5, state)
            self.table.setRowHeight(row, 56)
        self.metrics["matched"].setText(str(len(listings)))
        self.metrics["out"].setText(str(out_count))
        self.metrics["out"].setStyleSheet("color: #FF3B30; font-size: 30px; font-weight: 600;" if out_count else "color: #1D1D1F; font-size: 30px; font-weight: 600;")
        self.metrics["normal"].setText(str(normal_count))
        self.metrics["synced"].setText(datetime.now().strftime("%H:%M"))
        self.result_stack.setCurrentWidget(self.table if listings else self.empty_state)
        if not listings:
            self.empty_state.setText("没有匹配的 SKU，请尝试更换关键词。")
        self.refresh_excel_buttons()

    def closeEvent(self, event) -> None:
        self.clear_session()
        super().closeEvent(event)


def main() -> int:
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
