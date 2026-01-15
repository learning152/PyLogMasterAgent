# -*- coding: utf-8 -*-
"""告警列表组件模块

实现PyQt5告警列表组件，显示在主窗口的告警标签页中。
"""

from typing import Any, Dict, List, Optional

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QTableWidget, QTableWidgetItem, QHeaderView,
    QPushButton, QComboBox, QMessageBox
)
from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtGui import QColor

from ..models.alert import Alert, AlertStatus, Severity
from ..repository.alert_repository import AlertRepository
from ..agent.app_logger import get_logger
from .window_state_manager import WindowStateManager


class AlertsListWidget(QWidget):
    """告警列表组件

    在主窗口的告警标签页中显示告警列表。
    """

    # 信号
    alert_selected = pyqtSignal(object)  # 告警被选中

    def __init__(self, alert_repository: AlertRepository, parent=None):
        """初始化告警列表组件

        Args:
            alert_repository: 告警仓库
            parent: 父组件
        """
        super().__init__(parent)

        self._alert_repository = alert_repository
        self._logger = get_logger()
        self._current_alerts: List[Alert] = []

        # 窗口状态管理器
        self._widget_state_manager = WindowStateManager()

        self._setup_ui()
        self._set_widget_names()
        self._load_widget_config()
        self._load_alerts()

        self._logger.debug("告警列表组件已初始化", "AlertsListWidget")

    def _setup_ui(self):
        """设置UI"""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(5, 5, 5, 5)

        # 工具栏
        toolbar = QHBoxLayout()

        toolbar.addWidget(QLabel("状态:"))

        self._status_combo = QComboBox()
        self._status_combo.addItems(["全部", "活跃", "已确认", "已解决"])
        self._status_combo.currentTextChanged.connect(self._filter_alerts)
        toolbar.addWidget(self._status_combo)

        toolbar.addWidget(QLabel("级别:"))

        self._severity_combo = QComboBox()
        self._severity_combo.addItems(["全部", "Critical", "High", "Warning", "Info"])
        self._severity_combo.currentTextChanged.connect(self._filter_alerts)
        toolbar.addWidget(self._severity_combo)

        toolbar.addStretch()

        refresh_button = QPushButton("刷新")
        refresh_button.clicked.connect(self._load_alerts)
        toolbar.addWidget(refresh_button)

        layout.addLayout(toolbar)

        # 告警表格
        self._table = QTableWidget()
        self._table.setColumnCount(6)
        self._table.setHorizontalHeaderLabels([
            "时间", "级别", "规则", "标题", "状态", "事件ID"
        ])

        header = self._table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.Stretch)
        header.setSectionResizeMode(3, QHeaderView.Stretch)
        header.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(5, QHeaderView.ResizeToContents)

        self._table.setSelectionBehavior(QTableWidget.SelectRows)
        self._table.setEditTriggers(QTableWidget.NoEditTriggers)
        self._table.setSelectionMode(QTableWidget.SingleSelection)
        self._table.itemSelectionChanged.connect(self._on_selection_changed)
        self._table.cellDoubleClicked.connect(self._show_alert_detail)

        layout.addWidget(self._table)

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

        self._table.itemSelectionChanged.connect(self._update_button_state)

        button_layout.addStretch()

        layout.addLayout(button_layout)

        # 状态栏
        status_layout = QHBoxLayout()
        self._status_label = QLabel("共 0 条告警")
        status_layout.addStretch()
        status_layout.addWidget(self._status_label)
        layout.addLayout(status_layout)

    def _set_widget_names(self) -> None:
        """设置控件名称以便状态管理器识别"""
        self._table.setObjectName("alerts_table")

    def _load_widget_config(self) -> None:
        """加载Widget配置（表格列宽、筛选条件）"""
        try:
            # 加载表格列宽
            self._widget_state_manager.load_and_apply("alerts_list", self)

            # 加载筛选条件
            state = self._widget_state_manager.load_state("alerts_list")
            if state and state.custom_state:
                status_filter = state.custom_state.get("status_filter", "全部")
                severity_filter = state.custom_state.get("severity_filter", "全部")

                # 设置筛选条件
                index = self._status_combo.findText(status_filter)
                if index >= 0:
                    self._status_combo.setCurrentIndex(index)

                index = self._severity_combo.findText(severity_filter)
                if index >= 0:
                    self._severity_combo.setCurrentIndex(index)

            self._logger.debug("告警列表Widget配置已加载", "AlertsListWidget")
        except Exception as e:
            self._logger.warning(f"加载告警列表Widget配置失败: {e}", "AlertsListWidget")

    def _save_widget_config(self) -> None:
        """保存Widget配置（表格列宽、筛选条件）"""
        try:
            # 保存表格列宽等
            self._widget_state_manager.save_state_from_widget(self, "alerts_list")

            # 保存筛选条件到 custom_state
            state = self._widget_state_manager.load_state("alerts_list")
            if state is None:
                from ..models.window_state import WindowState
                state = WindowState(window_name="alerts_list")

            custom_state: Dict[str, Any] = state.custom_state or {}
            custom_state["status_filter"] = self._status_combo.currentText()
            custom_state["severity_filter"] = self._severity_combo.currentText()
            state.custom_state = custom_state

            self._widget_state_manager.save_state("alerts_list", state)
            self._logger.debug("告警列表Widget配置已保存", "AlertsListWidget")
        except Exception as e:
            self._logger.warning(f"保存告警列表Widget配置失败: {e}", "AlertsListWidget")

    def _load_alerts(self):
        """加载告警数据"""
        try:
            self._current_alerts = self._alert_repository.query_alerts(limit=1000)
            self._update_table()
            self._logger.debug(f"已加载 {len(self._current_alerts)} 条告警", "AlertsListWidget")
        except Exception as e:
            self._logger.error(f"加载告警失败: {e}", "AlertsListWidget", exc=e)
            self._status_label.setText(f"加载失败: {e}")

    def _update_table(self):
        """更新表格显示"""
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
        self._table.setRowCount(0)

        for alert in filtered:
            row = self._table.rowCount()
            self._table.insertRow(row)

            # 时间
            time_str = alert.created_at.strftime("%Y-%m-%d %H:%M:%S") if alert.created_at else "-"
            self._table.setItem(row, 0, QTableWidgetItem(time_str))

            # 级别（带颜色）
            level_item = QTableWidgetItem(alert.severity.value)
            level_item.setForeground(self._severity_color(alert.severity))
            self._table.setItem(row, 1, level_item)

            # 规则名称
            self._table.setItem(row, 2, QTableWidgetItem(alert.rule_name))

            # 标题
            self._table.setItem(row, 3, QTableWidgetItem(alert.title))

            # 状态
            self._table.setItem(row, 4, QTableWidgetItem(alert.status.display_name))

            # 事件ID
            self._table.setItem(row, 5, QTableWidgetItem(str(alert.event_id)))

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
        self._update_table()
        # 保存筛选条件
        self._save_widget_config()

    def _update_button_state(self):
        """更新按钮状态"""
        has_selection = self._table.currentRow() >= 0
        self._acknowledge_button.setEnabled(has_selection)
        self._resolve_button.setEnabled(has_selection)

    def _get_selected_alert(self) -> Optional[Alert]:
        """获取选中的告警"""
        row = self._table.currentRow()
        if row < 0:
            return None
        return self._current_alerts[row] if row < len(self._current_alerts) else None

    def _acknowledge_alert(self):
        """确认选中的告警"""
        alert = self._get_selected_alert()
        if alert and alert.status == AlertStatus.ACTIVE:
            try:
                self._alert_repository.acknowledge_alert(alert.id, "User")
                self._load_alerts()
            except Exception as e:
                QMessageBox.critical(self, "错误", f"确认告警失败: {e}")

    def _resolve_alert(self):
        """解决选中的告警"""
        alert = self._get_selected_alert()
        if alert and alert.status != AlertStatus.RESOLVED:
            try:
                self._alert_repository.resolve_alert(alert.id, "User")
                self._load_alerts()
            except Exception as e:
                QMessageBox.critical(self, "错误", f"解决告警失败: {e}")

    def _on_selection_changed(self):
        """选择变化处理"""
        alert = self._get_selected_alert()
        if alert:
            self.alert_selected.emit(alert)

    def _show_alert_detail(self, row: int, column: int):
        """显示告警详情

        Args:
            row: 行号
            column: 列号
        """
        alert = self._get_selected_alert()
        if not alert:
            return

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

    def refresh(self):
        """刷新告警列表"""
        self._load_alerts()
