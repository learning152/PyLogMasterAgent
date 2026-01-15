# -*- coding: utf-8 -*-
"""告警历史对话框模块

实现PyQt5告警历史查看对话框。
"""

from typing import List, Optional
from datetime import datetime

from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout,
    QWidget, QLabel, QPushButton, QTableWidget,
    QTableWidgetItem, QHeaderView, QMessageBox,
    QGroupBox, QComboBox, QDateEdit
)
from PyQt5.QtCore import Qt, QDate
from PyQt5.QtGui import QColor

from ..models.alert import Alert, AlertStatus, Severity
from ..repository.alert_repository import AlertRepository
from ..agent.app_logger import get_logger, log_ui_action, log_ui_error
from ..agent.operation_logger import OperationLogger, OperationType
from typing import Optional
from .stateful_dialog import StatefulDialog


class AlertHistoryDialog(StatefulDialog):
    """告警历史对话框

    查看和管理历史告警。
    """

    def __init__(self, alert_repository: AlertRepository, parent=None, operation_logger: Optional[OperationLogger] = None):
        """初始化告警历史对话框

        Args:
            alert_repository: 告警仓库
            parent: 父组件
            operation_logger: 操作日志记录器
        """
        super().__init__("alert_history_dialog", parent)

        self._alert_repository = alert_repository
        self._logger = get_logger()
        self._operation_logger = operation_logger
        self._current_alerts: List[Alert] = []

        self._setup_ui()
        self._load_alerts()

        # 记录窗口打开
        if self._operation_logger:
            self._operation_logger.log_window_open(
                window_name="AlertHistoryDialog",
                ui_state=self._operation_logger.get_ui_snapshot(self),
                details={"alert_count": len(self._current_alerts)}
            )

        self._logger.debug("告警历史对话框已初始化", "AlertHistoryDialog")

    def _setup_ui(self):
        """设置UI"""
        self.setWindowTitle("告警历史")
        self.setMinimumSize(900, 600)

        layout = QVBoxLayout(self)

        # 筛选区域
        filter_group = QGroupBox("筛选条件")
        filter_layout = QHBoxLayout()

        filter_layout.addWidget(QLabel("状态:"))
        self._status_combo = QComboBox()
        self._status_combo.addItems(["全部", "活跃", "已确认", "已解决"])
        self._status_combo.currentTextChanged.connect(self._filter_alerts)
        filter_layout.addWidget(self._status_combo)

        filter_layout.addWidget(QLabel("级别:"))
        self._severity_combo = QComboBox()
        self._severity_combo.addItems(["全部", "Critical", "High", "Warning", "Info"])
        self._severity_combo.currentTextChanged.connect(self._filter_alerts)
        filter_layout.addWidget(self._severity_combo)

        filter_layout.addStretch()

        refresh_button = QPushButton("刷新")
        refresh_button.clicked.connect(self._load_alerts)
        filter_layout.addWidget(refresh_button)

        filter_group.setLayout(filter_layout)
        layout.addWidget(filter_group)

        # 告警列表
        self._alert_table = QTableWidget()
        self._alert_table.setColumnCount(6)
        self._alert_table.setHorizontalHeaderLabels([
            "时间", "级别", "规则", "标题", "状态", "事件ID"
        ])

        header = self._alert_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.Stretch)
        header.setSectionResizeMode(3, QHeaderView.Stretch)
        header.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(5, QHeaderView.ResizeToContents)

        self._alert_table.setSelectionBehavior(QTableWidget.SelectRows)
        self._alert_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self._alert_table.setSelectionMode(QTableWidget.SingleSelection)
        self._alert_table.cellDoubleClicked.connect(self._show_alert_detail)

        layout.addWidget(self._alert_table)

        # 操作按钮
        button_layout = QHBoxLayout()

        self._acknowledge_button = QPushButton("确认告警")
        self._acknowledge_button.clicked.connect(self._acknowledge_alert)
        self._acknowledge_button.setEnabled(False)
        button_layout.addWidget(self._acknowledge_button)

        self._resolve_button = QPushButton("解决告警")
        self._resolve_button.clicked.connect(self._resolve_alert)
        self._resolve_button.setEnabled(False)
        button_layout.addWidget(self._resolve_button)

        self._alert_table.itemSelectionChanged.connect(self._update_button_state)

        button_layout.addStretch()

        close_button = QPushButton("关闭")
        close_button.clicked.connect(self.accept)
        button_layout.addWidget(close_button)

        layout.addLayout(button_layout)

        # 状态栏
        self._status_label = QLabel()
        layout.addWidget(self._status_label)

    def _load_alerts(self):
        """加载告警数据"""
        try:
            self._current_alerts = self._alert_repository.query_alerts(limit=1000)
            self._update_table()
            self._status_label.setText(f"共 {len(self._current_alerts)} 条告警")
            log_ui_action("AlertHistoryDialog", "加载告警", {"count": len(self._current_alerts)}, "Alert")
        except Exception as e:
            log_ui_error("AlertHistoryDialog", "加载告警", str(e), e)
            self._logger.error(f"加载告警失败: {e}", "AlertHistoryDialog", exc=e)
            QMessageBox.critical(self, "错误", f"加载告警失败: {e}")

    def _update_table(self):
        """更新告警表格"""
        # 应用筛选
        filtered = self._current_alerts
        status_filter = self._status_combo.currentText()
        severity_filter = self._severity_combo.currentText()

        if status_filter != "全部":
            status_map = {
                "活跃": AlertStatus.ACTIVE,
                "已确认": AlertStatus.ACKNOWLEDGED,
                "已解决": AlertStatus.RESOLVED
            }
            if status_filter in status_map:
                filtered = [a for a in filtered if a.status == status_map[status_filter]]

        if severity_filter != "全部":
            filtered = [a for a in filtered if a.severity.value == severity_filter]

        # 填充表格
        self._alert_table.setRowCount(0)

        for alert in filtered:
            row = self._alert_table.rowCount()
            self._alert_table.insertRow(row)

            # 时间
            time_str = alert.created_at.strftime("%Y-%m-%d %H:%M:%S") if alert.created_at else "-"
            self._alert_table.setItem(row, 0, QTableWidgetItem(time_str))

            # 级别（带颜色）
            level_item = QTableWidgetItem(alert.severity.value)
            level_item.setForeground(self._severity_color(alert.severity))
            self._alert_table.setItem(row, 1, level_item)

            # 规则名称
            self._alert_table.setItem(row, 2, QTableWidgetItem(alert.rule_name))

            # 标题
            self._alert_table.setItem(row, 3, QTableWidgetItem(alert.title))

            # 状态
            self._alert_table.setItem(row, 4, QTableWidgetItem(alert.status.display_name))

            # 事件ID
            self._alert_table.setItem(row, 5, QTableWidgetItem(str(alert.event_id)))

        self._status_label.setText(f"显示 {len(filtered)} 条告警（共 {len(self._current_alerts)} 条）")

    def _severity_color(self, severity: Severity) -> QColor:
        """获取严重级别对应的颜色"""
        colors = {
            Severity.INFO: QColor("#2196F3"),
            Severity.WARNING: QColor("#FF9800"),
            Severity.HIGH: QColor("#FF5722"),
            Severity.CRITICAL: QColor("#F44336"),
        }
        return colors.get(severity, QColor("#666"))

    def _filter_alerts(self):
        """筛选告警"""
        status_filter = self._status_combo.currentText()
        severity_filter = self._severity_combo.currentText()

        log_ui_action("AlertHistoryDialog", "筛选告警", {
            "status": status_filter,
            "severity": severity_filter
        }, "Alert")

        # 记录到操作日志
        if self._operation_logger:
            self._operation_logger.log_action(
                window_name="AlertHistoryDialog",
                action=OperationType.FILTER_CHANGE,
                details={
                    "status_filter": status_filter,
                    "severity_filter": severity_filter
                },
                ui_state=self._operation_logger.get_ui_snapshot(self)
            )

        self._update_table()

    def _update_button_state(self):
        """更新按钮状态"""
        has_selection = self._alert_table.currentRow() >= 0
        self._acknowledge_button.setEnabled(has_selection)
        self._resolve_button.setEnabled(has_selection)

    def _get_selected_alert(self) -> Optional[Alert]:
        """获取选中的告警"""
        row = self._alert_table.currentRow()
        if row < 0:
            return None

        # 根据筛选后的表格行号获取原始告警
        # 这里简化处理，实际应用中可能需要更精确的映射
        return self._current_alerts[row] if row < len(self._current_alerts) else None

    def _acknowledge_alert(self):
        """确认选中的告警"""
        alert = self._get_selected_alert()
        if alert and alert.status == AlertStatus.ACTIVE:
            try:
                self._alert_repository.acknowledge_alert(alert.id, "User")

                # 记录到操作日志
                if self._operation_logger:
                    self._operation_logger.log_action(
                        window_name="AlertHistoryDialog",
                        action=OperationType.BUTTON_CLICK,
                        details={
                            "action": "acknowledge_alert",
                            "alert_id": alert.id,
                            "rule_name": alert.rule_name,
                            "severity": alert.severity.value
                        },
                        ui_state=self._operation_logger.get_ui_snapshot(self)
                    )

                log_ui_action("AlertHistoryDialog", "确认告警", {"id": alert.id, "rule": alert.rule_name}, "Alert")
                self._load_alerts()
            except Exception as e:
                log_ui_error("AlertHistoryDialog", "确认告警", str(e), e)
                QMessageBox.critical(self, "错误", f"确认告警失败: {e}")

    def _resolve_alert(self):
        """解决选中的告警"""
        alert = self._get_selected_alert()
        if alert and alert.status != AlertStatus.RESOLVED:
            try:
                self._alert_repository.resolve_alert(alert.id, "User")

                # 记录到操作日志
                if self._operation_logger:
                    self._operation_logger.log_action(
                        window_name="AlertHistoryDialog",
                        action=OperationType.BUTTON_CLICK,
                        details={
                            "action": "resolve_alert",
                            "alert_id": alert.id,
                            "rule_name": alert.rule_name,
                            "severity": alert.severity.value
                        },
                        ui_state=self._operation_logger.get_ui_snapshot(self)
                    )

                log_ui_action("AlertHistoryDialog", "解决告警", {"id": alert.id, "rule": alert.rule_name}, "Alert")
                self._load_alerts()
            except Exception as e:
                log_ui_error("AlertHistoryDialog", "解决告警", str(e), e)
                QMessageBox.critical(self, "错误", f"解决告警失败: {e}")

    def _show_alert_detail(self, row: int, column: int):
        """显示告警详情

        Args:
            row: 行号
            column: 列号
        """
        alert = self._get_selected_alert()
        if not alert:
            return

        # 记录到操作日志
        if self._operation_logger:
            self._operation_logger.log_action(
                window_name="AlertHistoryDialog",
                action=OperationType.BUTTON_CLICK,
                details={
                    "action": "view_alert_detail",
                    "alert_id": alert.id,
                    "rule_name": alert.rule_name
                },
                ui_state=self._operation_logger.get_ui_snapshot(self)
            )

        detail_text = f"""告警详情

规则名称: {alert.rule_name}
标题: {alert.title}
描述: {alert.description}
严重级别: {alert.severity.value}
状态: {alert.status.display_name}
事件ID: {alert.event_id}
创建时间: {alert.created_at.strftime('%Y-%m-%d %H:%M:%S') if alert.created_at else '-'}
"""

        QMessageBox.information(self, "告警详情", detail_text)

    def _save_custom_state(self) -> None:
        """保存自定义状态（筛选条件和表格列宽）"""
        # 保存筛选条件
        self.set_custom_state("status_filter", self._status_combo.currentText())
        self.set_custom_state("severity_filter", self._severity_combo.currentText())

        # 保存表格列宽
        self.save_table_column_widths(self._alert_table, "table_column_widths")

    def _apply_custom_state(self, custom_state: dict) -> None:
        """应用自定义状态（筛选条件和表格列宽）"""
        # 恢复筛选条件
        status_filter = custom_state.get("status_filter")
        if status_filter:
            index = self._status_combo.findText(status_filter)
            if index >= 0:
                self._status_combo.setCurrentIndex(index)

        severity_filter = custom_state.get("severity_filter")
        if severity_filter:
            index = self._severity_combo.findText(severity_filter)
            if index >= 0:
                self._severity_combo.setCurrentIndex(index)

        # 恢复表格列宽
        self.restore_table_column_widths(self._alert_table, "table_column_widths")

    def accept(self) -> None:
        """接受并关闭对话框"""
        if self._operation_logger:
            self._operation_logger.log_window_close(
                window_name="AlertHistoryDialog",
                ui_state=self._operation_logger.get_ui_snapshot(self),
                details={
                    "alert_count": len(self._current_alerts),
                    "status_filter": self._status_combo.currentText(),
                    "severity_filter": self._severity_combo.currentText()
                }
            )
        super().accept()
