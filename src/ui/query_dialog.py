# -*- coding: utf-8 -*-
"""日志查询对话框模块

实现PyQt5日志查询对话框，支持多条件查询和导出。
"""

from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Optional

from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QFormLayout,
    QWidget, QLabel, QLineEdit, QComboBox, QPushButton,
    QTableWidget, QTableWidgetItem, QHeaderView,
    QMessageBox, QCheckBox, QGroupBox, QDateEdit,
    QFileDialog, QSpinBox
)
from PyQt5.QtCore import Qt, pyqtSignal, QDate
from PyQt5.QtGui import QFont

from ..models.log_event import LogEvent
from ..models.filter_criteria import FilterCriteria
from ..agent.app_logger import get_logger, log_ui_action, log_ui_error
from ..agent.operation_logger import OperationLogger, OperationType
from typing import Optional
from .stateful_dialog import StatefulDialog


class LogQueryDialog(StatefulDialog):
    """日志查询对话框

    支持多条件查询历史日志，并支持导出功能。
    """

    # 信号：查询请求
    query_requested = pyqtSignal(object)

    def __init__(self, event_repository, parent=None, operation_logger: Optional[OperationLogger] = None):
        """初始化日志查询对话框

        Args:
            event_repository: 事件仓库
            parent: 父组件
            operation_logger: 操作日志记录器
        """
        super().__init__("log_query_dialog", parent)

        self._event_repository = event_repository
        self._logger = get_logger()
        self._operation_logger = operation_logger
        self._last_results: List[LogEvent] = []

        self._setup_ui()

        # 设置默认时间范围（最近24小时）
        self._to_date.setDate(QDate.currentDate())
        self._from_date.setDate(QDate.currentDate().addDays(-1))

        # 记录窗口打开
        if self._operation_logger:
            self._operation_logger.log_window_open(
                window_name="LogQueryDialog",
                ui_state=self._operation_logger.get_ui_snapshot(self),
                details={}
            )

        self._logger.debug("日志查询对话框已初始化", "LogQueryDialog")

    def _setup_ui(self):
        """设置UI"""
        self.setWindowTitle("日志查询")
        self.setMinimumSize(800, 600)

        layout = QVBoxLayout(self)

        # 查询条件区域
        condition_group = QGroupBox("查询条件")
        condition_layout = QFormLayout()

        # 时间范围
        date_layout = QHBoxLayout()
        self._from_date = QDateEdit()
        self._from_date.setCalendarPopup(True)
        self._from_date.setDisplayFormat("yyyy-MM-dd")
        self._to_date = QDateEdit()
        self._to_date.setCalendarPopup(True)
        self._to_date.setDisplayFormat("yyyy-MM-dd")

        date_layout.addWidget(QLabel("从:"))
        date_layout.addWidget(self._from_date)
        date_layout.addWidget(QLabel("到:"))
        date_layout.addWidget(self._to_date)
        date_layout.addStretch()

        condition_layout.addRow("时间范围:", date_layout)

        # 事件ID
        self._event_id_edit = QLineEdit()
        self._event_id_edit.setPlaceholderText("如: 4624")
        condition_layout.addRow("事件ID:", self._event_id_edit)

        # 级别
        level_layout = QHBoxLayout()
        self._level_check_info = QCheckBox("Info")
        self._level_check_warning = QCheckBox("Warning")
        self._level_check_error = QCheckBox("Error")
        self._level_check_critical = QCheckBox("Critical")
        level_layout.addWidget(self._level_check_info)
        level_layout.addWidget(self._level_check_warning)
        level_layout.addWidget(self._level_check_error)
        level_layout.addWidget(self._level_check_critical)
        level_layout.addStretch()

        condition_layout.addRow("日志级别:", level_layout)

        # 关键字
        self._keyword_edit = QLineEdit()
        self._keyword_edit.setPlaceholderText("搜索消息中的关键字")
        condition_layout.addRow("关键字:", self._keyword_edit)

        # 限制结果数
        self._limit_spin = QSpinBox()
        self._limit_spin.setRange(100, 10000)
        self._limit_spin.setValue(1000)
        self._limit_spin.setSingleStep(100)
        self._limit_spin.setSuffix(" 条")

        condition_layout.addRow("最大结果:", self._limit_spin)

        condition_group.setLayout(condition_layout)
        layout.addWidget(condition_group)

        # 按钮区域
        button_layout = QHBoxLayout()

        query_button = QPushButton("查询")
        query_button.clicked.connect(self._execute_query)
        button_layout.addWidget(query_button)

        clear_button = QPushButton("清空条件")
        clear_button.clicked.connect(self._clear_conditions)
        button_layout.addWidget(clear_button)

        button_layout.addStretch()

        export_csv_button = QPushButton("导出CSV")
        export_csv_button.clicked.connect(lambda: self._export_data("csv"))
        button_layout.addWidget(export_csv_button)

        export_json_button = QPushButton("导出JSON")
        export_json_button.clicked.connect(lambda: self._export_data("json"))
        button_layout.addWidget(export_json_button)

        layout.addLayout(button_layout)

        # 结果区域
        result_group = QGroupBox("查询结果")
        result_layout = QVBoxLayout()

        self._result_table = QTableWidget()
        self._result_table.setColumnCount(6)
        self._result_table.setHorizontalHeaderLabels([
            "时间", "级别", "事件ID", "来源", "计算机", "消息"
        ])

        header = self._result_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(5, QHeaderView.Stretch)

        self._result_table.setSelectionBehavior(QTableWidget.SelectRows)
        self._result_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self._result_table.setSelectionMode(QTableWidget.SingleSelection)

        result_layout.addWidget(self._result_table)

        # 状态信息
        self._status_label = QLabel("请输入查询条件并点击查询")
        result_layout.addWidget(self._status_label)

        result_group.setLayout(result_layout)
        layout.addWidget(result_group)

        # 关闭按钮
        close_layout = QHBoxLayout()
        close_layout.addStretch()

        close_button = QPushButton("关闭")
        close_button.clicked.connect(self.accept)
        close_layout.addWidget(close_button)

        layout.addLayout(close_layout)

    def _execute_query(self):
        """执行查询"""
        try:
            # 构建查询条件
            # 转换为元组以符合FilterCriteria要求
            event_ids = tuple(self._parse_event_ids()) if self._parse_event_ids() else ()
            levels = tuple(self._parse_levels()) if self._parse_levels() else ()
            keywords = tuple([self._keyword_edit.text().strip()]) if self._keyword_edit.text().strip() else ()

            criteria = FilterCriteria(
                start_time=datetime.combine(
                    self._from_date.date().toPyDate(),
                    datetime.min.time()
                ),
                end_time=datetime.combine(
                    self._to_date.date().toPyDate(),
                    datetime.max.time()
                ),
                event_ids=event_ids,
                levels=levels,
                keywords=keywords,
                max_page_size=self._limit_spin.value()
            )

            # 记录查询条件
            log_ui_action("LogQueryDialog", "执行查询", {
                "start_date": self._from_date.date().toString("yyyy-MM-dd"),
                "end_date": self._to_date.date().toString("yyyy-MM-dd"),
                "event_ids": len(event_ids) if event_ids else 0,
                "levels": len(levels) if levels else 0,
                "keyword": self._keyword_edit.text().strip() or "无",
                "limit": self._limit_spin.value()
            }, "Query")

            # 记录到操作日志
            if self._operation_logger:
                self._operation_logger.log_action(
                    window_name="LogQueryDialog",
                    action=OperationType.BUTTON_CLICK,
                    details={
                        "action": "execute_query",
                        "start_date": self._from_date.date().toString("yyyy-MM-dd"),
                        "end_date": self._to_date.date().toString("yyyy-MM-dd"),
                        "event_ids": len(event_ids) if event_ids else 0,
                        "levels": len(levels) if levels else 0,
                        "keyword": self._keyword_edit.text().strip() or "无",
                        "limit": self._limit_spin.value()
                    },
                    ui_state=self._operation_logger.get_ui_snapshot(self)
                )

            # 执行查询
            self._status_label.setText("查询中...")
            results = self._event_repository.query_events(criteria)
            self._last_results = results

            # 更新结果显示
            self._update_results(results)

            log_ui_action("LogQueryDialog", "查询完成", {"count": len(results)}, "Query")

        except Exception as e:
            log_ui_error("LogQueryDialog", "执行查询", str(e), e)
            self._logger.error(f"查询失败: {e}", "LogQueryDialog", exc=e)
            QMessageBox.critical(self, "查询失败", f"查询失败: {e}")
            self._status_label.setText("查询失败")

    def _parse_event_ids(self) -> Optional[List[int]]:
        """解析事件ID列表"""
        text = self._event_id_edit.text().strip()
        if not text:
            return None

        try:
            return [int(x.strip()) for x in text.split(",")]
        except ValueError:
            return None

    def _parse_levels(self) -> Optional[List[str]]:
        """解析日志级别"""
        levels = []
        if self._level_check_info.isChecked():
            levels.append("Info")
        if self._level_check_warning.isChecked():
            levels.append("Warning")
        if self._level_check_error.isChecked():
            levels.append("Error")
        if self._level_check_critical.isChecked():
            levels.append("Critical")

        return levels if levels else None

    def _update_results(self, results: List[LogEvent]):
        """更新结果显示

        Args:
            results: 查询结果
        """
        self._result_table.setRowCount(0)

        for event in results:
            row = self._result_table.rowCount()
            self._result_table.insertRow(row)

            self._result_table.setItem(row, 0, QTableWidgetItem(
                event.timestamp.strftime("%Y-%m-%d %H:%M:%S") if event.timestamp else "-"
            ))
            self._result_table.setItem(row, 1, QTableWidgetItem(event.level or "-"))
            self._result_table.setItem(row, 2, QTableWidgetItem(str(event.event_id)))
            self._result_table.setItem(row, 3, QTableWidgetItem(event.source or "-"))
            self._result_table.setItem(row, 4, QTableWidgetItem(event.computer or "-"))

            message = (event.message or "")[:100]
            if len(event.message or "") > 100:
                message += "..."
            self._result_table.setItem(row, 5, QTableWidgetItem(message))

        self._status_label.setText(f"查询完成: 共 {len(results)} 条结果")

    def _clear_conditions(self):
        """清空查询条件"""
        self._event_id_edit.clear()
        self._level_check_info.setChecked(False)
        self._level_check_warning.setChecked(False)
        self._level_check_error.setChecked(False)
        self._level_check_critical.setChecked(False)
        self._keyword_edit.clear()

    def _export_data(self, format: str):
        """导出查询结果

        Args:
            format: 导出格式 (csv/json)
        """
        if not self._last_results:
            QMessageBox.warning(self, "提示", "没有可导出的数据")
            return

        file_filter = "CSV Files (*.csv)" if format == "csv" else "JSON Files (*.json)"
        default_name = f"logs_{datetime.now().strftime('%Y%m%d_%H%M%S')}.{format}"

        file_path, _ = QFileDialog.getSaveFileName(
            self, "导出日志", default_name, file_filter
        )

        if file_path:
            try:
                if format == "csv":
                    self._export_csv(file_path)
                else:
                    self._export_json(file_path)

                # 记录到操作日志
                if self._operation_logger:
                    self._operation_logger.log_action(
                        window_name="LogQueryDialog",
                        action=OperationType.BUTTON_CLICK,
                        details={
                            "action": "export_data",
                            "format": format.upper(),
                            "file": Path(file_path).name,
                            "count": len(self._last_results)
                        },
                        ui_state=self._operation_logger.get_ui_snapshot(self)
                    )

                log_ui_action("LogQueryDialog", "导出数据", {
                    "format": format.upper(),
                    "file": Path(file_path).name,
                    "count": len(self._last_results)
                }, "Query")
                QMessageBox.information(self, "成功", f"数据已导出到:\n{file_path}")
            except Exception as e:
                log_ui_error("LogQueryDialog", "导出数据", str(e), e)
                QMessageBox.critical(self, "导出失败", f"导出失败: {e}")

    def _export_csv(self, file_path: str):
        """导出为CSV格式"""
        import csv
        with open(file_path, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow(["时间", "级别", "事件ID", "来源", "计算机", "消息"])

            for event in self._last_results:
                writer.writerow([
                    event.timestamp.strftime("%Y-%m-%d %H:%M:%S") if event.timestamp else "",
                    event.level or "",
                    event.event_id,
                    event.source or "",
                    event.computer or "",
                    event.message or ""
                ])

    def _export_json(self, file_path: str):
        """导出为JSON格式"""
        import json
        data = [e.to_dict() if hasattr(e, 'to_dict') else {
            "timestamp": str(e.timestamp),
            "level": e.level,
            "event_id": e.event_id,
            "source": e.source,
            "message": e.message
        } for e in self._last_results]

        with open(file_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def _save_custom_state(self) -> None:
        """保存自定义状态（查询条件和表格列宽）"""
        # 保存时间范围
        self.set_custom_state("from_date", self._from_date.date().toString("yyyy-MM-dd"))
        self.set_custom_state("to_date", self._to_date.date().toString("yyyy-MM-dd"))

        # 保存事件ID
        self.set_custom_state("event_id", self._event_id_edit.text())

        # 保存级别复选框状态
        self.set_custom_state("level_info", self._level_check_info.isChecked())
        self.set_custom_state("level_warning", self._level_check_warning.isChecked())
        self.set_custom_state("level_error", self._level_check_error.isChecked())
        self.set_custom_state("level_critical", self._level_check_critical.isChecked())

        # 保存关键字
        self.set_custom_state("keyword", self._keyword_edit.text())

        # 保存限制
        self.set_custom_state("limit", self._limit_spin.value())

        # 保存表格列宽
        self.save_table_column_widths(self._result_table, "result_table_widths")

    def _apply_custom_state(self, custom_state: dict) -> None:
        """应用自定义状态（查询条件和表格列宽）"""
        # 恢复时间范围
        from_date_str = custom_state.get("from_date")
        to_date_str = custom_state.get("to_date")
        if from_date_str:
            self._from_date.setDate(QDate.fromString(from_date_str, "yyyy-MM-dd"))
        if to_date_str:
            self._to_date.setDate(QDate.fromString(to_date_str, "yyyy-MM-dd"))

        # 恢复事件ID
        if "event_id" in custom_state:
            self._event_id_edit.setText(custom_state["event_id"])

        # 恢复级别复选框状态
        if "level_info" in custom_state:
            self._level_check_info.setChecked(custom_state["level_info"])
        if "level_warning" in custom_state:
            self._level_check_warning.setChecked(custom_state["level_warning"])
        if "level_error" in custom_state:
            self._level_check_error.setChecked(custom_state["level_error"])
        if "level_critical" in custom_state:
            self._level_check_critical.setChecked(custom_state["level_critical"])

        # 恢复关键字
        if "keyword" in custom_state:
            self._keyword_edit.setText(custom_state["keyword"])

        # 恢复限制
        if "limit" in custom_state:
            self._limit_spin.setValue(custom_state["limit"])

        # 恢复表格列宽
        self.restore_table_column_widths(self._result_table, "result_table_widths")

    def accept(self) -> None:
        """接受并关闭对话框"""
        if self._operation_logger:
            self._operation_logger.log_window_close(
                window_name="LogQueryDialog",
                ui_state=self._operation_logger.get_ui_snapshot(self),
                details={
                    "result_count": len(self._last_results),
                    "has_executed_query": len(self._last_results) > 0
                }
            )
        super().accept()
