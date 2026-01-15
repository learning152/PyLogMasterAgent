# -*- coding: utf-8 -*-
"""分析结果展示组件

显示AI分析的结果，包括威胁分析、事件解释等。
支持单选/多选/全选删除操作。
"""

from datetime import datetime
from typing import List, Optional, Dict, Any, Set
from pathlib import Path

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
    QLabel, QTableWidget, QTableWidgetItem, QHeaderView,
    QGroupBox, QPushButton, QLineEdit, QComboBox,
    QDateEdit, QCheckBox, QFrame, QSplitter, QTextEdit,
    QMessageBox, QProgressBar, QWidgetAction, QToolButton, QMenu, QFileDialog
)
from PyQt5.QtCore import pyqtSignal, Qt, QDate, QTimer
from PyQt5.QtGui import QColor, QFont

from ..models.analysis import (
    AnalysisResult,
    AnalysisStatus,
    ThreatLevel,
    ThreatInfo,
    EventExplanation,
)
from ..repository.analysis_repository import AnalysisRepository
from ..agent.app_logger import get_logger, log_ui_action, log_ui_error
from ..agent.operation_logger import OperationLogger, OperationType
from ..services.export_utils import AnalysisExportFormatter


class AnalysisResultsTable(QTableWidget):
    """分析结果表格

    支持复选框选择和批量删除操作。
    """

    # 信号：选择结果改变
    selection_changed = pyqtSignal(object)
    # 信号：选中项数量变化
    selection_count_changed = pyqtSignal(int)

    def __init__(self, parent=None):
        """初始化表格"""
        super().__init__(parent)
        self._setup_ui()
        self._results: List[AnalysisResult] = []
        # 复选框状态：行号 -> 是否选中
        self._checked_rows: Set[int] = set()

    def _setup_ui(self):
        """设置UI"""
        # 增加一列用于复选框
        self.setColumnCount(9)
        self.setHorizontalHeaderLabels([
            "选择", "时间", "事件ID", "来源", "状态", "类型", "威胁等级",
            "描述", "耗时"
        ])

        # 设置列宽
        self.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)  # 复选框列
        self.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)  # 时间
        self.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)  # 事件ID
        self.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)  # 来源
        self.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeToContents)  # 状态
        self.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeToContents)  # 类型
        self.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeToContents)  # 威胁等级
        self.horizontalHeader().setSectionResizeMode(7, QHeaderView.Stretch)  # 描述
        self.horizontalHeader().setSectionResizeMode(8, QHeaderView.ResizeToContents)  # 耗时

        self.setEditTriggers(QTableWidget.NoEditTriggers)
        self.setSelectionBehavior(QTableWidget.SelectRows)
        self.setAlternatingRowColors(True)
        self.verticalHeader().setVisible(False)

        # 连接选择信号
        self.itemSelectionChanged.connect(self._on_selection_changed)
        # 连接单元格点击信号（用于点击整行切换复选框）
        self.cellClicked.connect(self._on_cell_clicked)

    def select_all_rows(self) -> None:
        """全选所有行"""
        if not self._results:
            return

        self._checked_rows.clear()
        self._checked_rows.update(range(len(self._results)))

        # 更新所有行的复选框显示
        for row in range(len(self._results)):
            container = self.cellWidget(row, 0)
            if container:
                checkbox = container.findChild(QCheckBox)
                if checkbox:
                    checkbox.blockSignals(True)
                    checkbox.setChecked(True)
                    checkbox.blockSignals(False)

        self.selection_count_changed.emit(len(self._checked_rows))

    def deselect_all_rows(self) -> None:
        """取消全选"""
        self._checked_rows.clear()

        # 更新所有行的复选框显示
        for row in range(len(self._results)):
            container = self.cellWidget(row, 0)
            if container:
                checkbox = container.findChild(QCheckBox)
                if checkbox:
                    checkbox.blockSignals(True)
                    checkbox.setChecked(False)
                    checkbox.blockSignals(False)

        self.selection_count_changed.emit(0)

    def _on_cell_clicked(self, row: int, column: int) -> None:
        """处理单元格点击

        点击整行任意位置都会切换该行的复选框状态。
        如果点击的是复选框本身，则复选框的 stateChanged 信号会处理。

        Args:
            row: 行号
            column: 列号
        """
        # 如果点击的是复选框列，不在这里处理（让复选框的 stateChanged 处理）
        # 点击其他列时，切换该行的复选框状态
        if column != 0 and 0 <= row < len(self._results):
            self._toggle_row_checkbox(row)

    def _toggle_row_checkbox(self, row: int) -> None:
        """切换指定行的复选框状态

        Args:
            row: 行号
        """
        container = self.cellWidget(row, 0)
        if container:
            checkbox = container.findChild(QCheckBox)
            if checkbox:
                # 切换状态
                new_state = not checkbox.isChecked()
                checkbox.blockSignals(True)
                checkbox.setChecked(new_state)
                checkbox.blockSignals(False)

                # 同步内部状态
                if new_state:
                    self._checked_rows.add(row)
                else:
                    self._checked_rows.discard(row)

                self.selection_count_changed.emit(len(self._checked_rows))

    def _on_checkbox_state_changed(self, row: int, state: int) -> None:
        """处理复选框状态变化（由复选框自身的 stateChanged 信号触发）

        Args:
            row: 行号
            state: 复选框状态 (Qt.Checked/Qt.Unchecked)
        """
        is_checked = (state == Qt.Checked)
        if is_checked:
            self._checked_rows.add(row)
        else:
            self._checked_rows.discard(row)

        self.selection_count_changed.emit(len(self._checked_rows))

    def get_selected_count(self) -> int:
        """获取选中的行数

        Returns:
            选中的行数
        """
        return len(self._checked_rows)

    def get_selected_ids(self) -> List[str]:
        """获取选中行的结果ID列表

        Returns:
            选中结果的ID列表
        """
        return [
            self._results[row].id
            for row in self._checked_rows
            if 0 <= row < len(self._results)
        ]

    def clear_selection(self) -> None:
        """清除所有选择"""
        self._checked_rows.clear()
        for row in range(len(self._results)):
            container = self.cellWidget(row, 0)
            if container:
                checkbox = container.findChild(QCheckBox)
                if checkbox:
                    checkbox.blockSignals(True)
                    checkbox.setChecked(False)
                    checkbox.blockSignals(False)

        self.selection_count_changed.emit(0)

    def _on_selection_changed(self):
        """处理选择变化"""
        current_row = self.currentRow()
        if 0 <= current_row < len(self._results):
            self.selection_changed.emit(self._results[current_row])
        else:
            self.selection_changed.emit(None)

    def load_results(self, results: List[AnalysisResult]) -> None:
        """加载分析结果

        Args:
            results: 分析结果列表
        """
        self._results = results
        self._checked_rows.clear()  # 清空选中状态
        self.setRowCount(len(results))

        for row, result in enumerate(results):
            # 第0列：复选框
            checkbox = QCheckBox()
            checkbox.setChecked(False)
            # 连接复选框的 stateChanged 信号，传递行号
            checkbox.stateChanged.connect(
                lambda state, r=row: self._on_checkbox_state_changed(r, state)
            )
            # 将复选框居中对齐
            checkbox_widget = QWidget()
            checkbox_layout = QHBoxLayout(checkbox_widget)
            checkbox_layout.addWidget(checkbox)
            checkbox_layout.setAlignment(Qt.AlignCenter)
            checkbox_layout.setContentsMargins(0, 0, 0, 0)
            self.setCellWidget(row, 0, checkbox_widget)

            # 从元数据中获取来源
            source = result.metadata.get("source", "-") if result.metadata else "-"

            # 第1列：时间
            time_item = QTableWidgetItem(
                result.created_at.strftime("%Y-%m-%d %H:%M:%S")
                if result.created_at else ""
            )
            time_item.setData(Qt.UserRole, result.id)
            self.setItem(row, 1, time_item)

            # 第2列：事件ID
            self.setItem(row, 2, QTableWidgetItem(str(result.event_id)))

            # 第3列：来源
            self.setItem(row, 3, QTableWidgetItem(str(source)))

            # 第4列：状态
            status_item = QTableWidgetItem(self._get_status_text(result.status))
            status_item.setForeground(self._get_status_color(result.status))
            self.setItem(row, 4, status_item)

            # 第5列：类型
            analysis_types = []
            if result.threat_info and result.threat_info.threat_level != ThreatLevel.NONE:
                analysis_types.append("威胁")
            if result.explanation:
                analysis_types.append("解释")
            self.setItem(row, 5, QTableWidgetItem(", ".join(analysis_types) or "分析"))

            # 第6列：威胁等级
            threat_level = result.threat_info.threat_level if result.threat_info else ThreatLevel.NONE
            threat_item = QTableWidgetItem(self._get_threat_text(threat_level))
            threat_item.setForeground(self._get_threat_color(threat_level))
            self.setItem(row, 6, threat_item)

            # 第7列：描述
            description = ""
            if result.explanation and result.explanation.summary:
                description = result.explanation.summary[:50]
            elif result.threat_info and result.threat_info.threat_type:
                description = result.threat_info.threat_type[:50]
            self.setItem(row, 7, QTableWidgetItem(description))

            # 第8列：耗时
            duration = f"{result.duration_ms:.0f}ms" if result.duration_ms else "-"
            self.setItem(row, 8, QTableWidgetItem(duration))

    def _get_status_text(self, status: AnalysisStatus) -> str:
        """获取状态文本"""
        return {
            AnalysisStatus.PENDING: "待处理",
            AnalysisStatus.ANALYZING: "分析中",
            AnalysisStatus.COMPLETED: "完成",
            AnalysisStatus.FAILED: "失败",
            AnalysisStatus.SKIPPED: "跳过",
        }.get(status, str(status))

    def _get_status_color(self, status: AnalysisStatus) -> QColor:
        """获取状态颜色"""
        return {
            AnalysisStatus.PENDING: QColor("#FFA726"),
            AnalysisStatus.ANALYZING: QColor("#42A5F5"),
            AnalysisStatus.COMPLETED: QColor("#66BB6A"),
            AnalysisStatus.FAILED: QColor("#EF5350"),
            AnalysisStatus.SKIPPED: QColor("#9E9E9E"),
        }.get(status, QColor("#000000"))

    def _get_threat_text(self, level: ThreatLevel) -> str:
        """获取威胁等级文本"""
        return {
            ThreatLevel.NONE: "无",
            ThreatLevel.LOW: "低",
            ThreatLevel.MEDIUM: "中",
            ThreatLevel.HIGH: "高",
            ThreatLevel.CRITICAL: "严重",
        }.get(level, str(level))

    def _get_threat_color(self, level: ThreatLevel) -> QColor:
        """获取威胁等级颜色

        颜色方案：从灰色(无威胁)到深红色(严重威胁)
        """
        return {
            ThreatLevel.NONE: QColor("#9E9E9E"),
            ThreatLevel.LOW: QColor("#FFA726"),
            ThreatLevel.MEDIUM: QColor("#FF9800"),
            ThreatLevel.HIGH: QColor("#F44336"),
            ThreatLevel.CRITICAL: QColor("#D32F2F"),
        }.get(level, QColor("#000000"))

    def get_selected_result(self) -> Optional[AnalysisResult]:
        """获取选中的结果"""
        current_row = self.currentRow()
        if 0 <= current_row < len(self._results):
            return self._results[current_row]
        return None


class AnalysisDetailPanel(QFrame):
    """分析结果详情面板"""

    def __init__(self, parent=None):
        """初始化详情面板"""
        super().__init__(parent)
        self._logger = get_logger()
        self._setup_ui()
        self._current_result: Optional[AnalysisResult] = None

    def _setup_ui(self):
        """设置UI"""
        self.setFrameStyle(QFrame.StyledPanel | QFrame.Raised)
        self.setLineWidth(1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 15, 15, 15)

        # 标题
        self._title_label = QLabel("选择一个分析结果查看详情")
        self._title_label.setStyleSheet("font-size: 16px; font-weight: bold;")
        layout.addWidget(self._title_label)

        # 详情内容
        self._content_text = QTextEdit()
        self._content_text.setReadOnly(True)
        self._content_text.setMaximumHeight(300)
        layout.addWidget(self._content_text)

        # 原始事件信息
        event_group = QGroupBox("原始事件信息")
        event_layout = QGridLayout()
        self._event_source_label = QLabel("-")
        self._event_level_label = QLabel("-")
        self._event_time_label = QLabel("-")
        self._event_category_label = QLabel("-")
        self._event_computer_label = QLabel("-")
        event_layout.addWidget(QLabel("来源:"), 0, 0)
        event_layout.addWidget(self._event_source_label, 0, 1)
        event_layout.addWidget(QLabel("事件级别:"), 1, 0)
        event_layout.addWidget(self._event_level_label, 1, 1)
        event_layout.addWidget(QLabel("事件时间:"), 2, 0)
        event_layout.addWidget(self._event_time_label, 2, 1)
        event_layout.addWidget(QLabel("日志名称:"), 3, 0)
        event_layout.addWidget(self._event_category_label, 3, 1)
        event_layout.addWidget(QLabel("计算机:"), 4, 0)
        event_layout.addWidget(self._event_computer_label, 4, 1)
        event_group.setLayout(event_layout)
        layout.addWidget(event_group)

        # 威胁信息
        threat_group = QGroupBox("威胁信息")
        threat_layout = QGridLayout()
        self._threat_level_label = QLabel("-")
        self._threat_category_label = QLabel("-")
        self._threat_confidence_label = QLabel("-")
        threat_layout.addWidget(QLabel("威胁等级:"), 0, 0)
        threat_layout.addWidget(self._threat_level_label, 0, 1)
        threat_layout.addWidget(QLabel("威胁类型:"), 1, 0)
        threat_layout.addWidget(self._threat_category_label, 1, 1)
        threat_layout.addWidget(QLabel("置信度:"), 2, 0)
        threat_layout.addWidget(self._threat_confidence_label, 2, 1)
        threat_group.setLayout(threat_layout)
        layout.addWidget(threat_group)

        # 统计信息
        stats_group = QGroupBox("分析统计")
        stats_layout = QGridLayout()
        self._tokens_label = QLabel("-")
        self._model_label = QLabel("-")
        self._duration_label = QLabel("-")
        stats_layout.addWidget(QLabel("使用Token:"), 0, 0)
        stats_layout.addWidget(self._tokens_label, 0, 1)
        stats_layout.addWidget(QLabel("使用模型:"), 1, 0)
        stats_layout.addWidget(self._model_label, 1, 1)
        stats_layout.addWidget(QLabel("分析耗时:"), 2, 0)
        stats_layout.addWidget(self._duration_label, 2, 1)
        stats_group.setLayout(stats_layout)
        layout.addWidget(stats_group)

        layout.addStretch()

    def show_result(self, result: Optional[AnalysisResult]) -> None:
        """显示分析结果详情

        Args:
            result: 分析结果
        """
        try:
            self._current_result = result

            if result is None:
                self._title_label.setText("选择一个分析结果查看详情")
                self._content_text.clear()
                self._event_source_label.setText("-")
                self._event_level_label.setText("-")
                self._event_time_label.setText("-")
                self._event_category_label.setText("-")
                self._event_computer_label.setText("-")
                self._threat_level_label.setText("-")
                self._threat_category_label.setText("-")
                self._threat_confidence_label.setText("-")
                self._tokens_label.setText("-")
                self._model_label.setText("-")
                self._duration_label.setText("-")
                return

            # 标题
            self._title_label.setText(f"事件 #{result.event_id} 分析结果")

            # 内容
            content = []

            if result.explanation:
                content.append("## 事件解释")
                if result.explanation.summary:
                    content.append(f"**摘要**: {result.explanation.summary}")
                if result.explanation.technical_explanation:
                    content.append(f"**详情**: {result.explanation.technical_explanation}")
                if result.explanation.business_impact:
                    content.append(f"**业务影响**: {result.explanation.business_impact}")
                if result.explanation.root_cause:
                    content.append(f"**根因**: {result.explanation.root_cause}")

            # 添加原始描述（如果有）
            if result.metadata and result.metadata.get("raw_description"):
                content.append("\n## 原始事件描述")
                content.append(result.metadata["raw_description"])

            self._content_text.setText("\n".join(content))

            # 原始事件信息
            if result.metadata:
                self._event_source_label.setText(result.metadata.get("source", "-"))
                self._event_level_label.setText(result.metadata.get("level", "-"))
                event_time = result.metadata.get("event_time", "")
                if event_time:
                    try:
                        from datetime import datetime
                        dt = datetime.fromisoformat(event_time)
                        self._event_time_label.setText(dt.strftime("%Y-%m-%d %H:%M:%S"))
                    except:
                        self._event_time_label.setText(event_time[:19])
                else:
                    self._event_time_label.setText("-")
                self._event_category_label.setText(result.metadata.get("task_category", "-"))
                self._event_computer_label.setText(result.metadata.get("computer", "-"))
            else:
                self._event_source_label.setText("-")
                self._event_level_label.setText("-")
                self._event_time_label.setText("-")
                self._event_category_label.setText("-")
                self._event_computer_label.setText("-")

            # 威胁信息
            if result.threat_info:
                threat = result.threat_info
                self._threat_level_label.setText(self._get_threat_text(threat.threat_level))
                self._threat_category_label.setText(threat.threat_type or "-")
                self._threat_confidence_label.setText(f"{threat.confidence}%" if threat.confidence else "-")
            else:
                self._threat_level_label.setText("无")
                self._threat_category_label.setText("-")
                self._threat_confidence_label.setText("-")

            # 统计信息
            self._tokens_label.setText(str(result.tokens_used) if result.tokens_used else "-")
            self._model_label.setText(result.model or "-")
            self._duration_label.setText(f"{result.duration_ms:.0f}ms" if result.duration_ms else "-")

        except Exception as e:
            self._logger.error(f"显示分析结果详情失败: {e}", "AnalysisDetailPanel", exc=e)
            # 显示错误提示
            self._title_label.setText("显示详情时发生错误")
            self._content_text.setText(f"错误: {str(e)}")

    def _get_threat_text(self, level: ThreatLevel) -> str:
        """获取威胁等级文本"""
        return {
            ThreatLevel.NONE: "无",
            ThreatLevel.LOW: "低",
            ThreatLevel.MEDIUM: "中",
            ThreatLevel.HIGH: "高",
            ThreatLevel.CRITICAL: "严重",
        }.get(level, str(level))


class AnalysisResultsWidget(QWidget):
    """分析结果展示组件

    提供分析结果的查询、筛选和详情展示功能。
    """

    # 信号：结果数量变化
    result_count_changed = pyqtSignal(int)

    def __init__(
        self,
        repository: AnalysisRepository,
        parent=None,
        operation_logger: Optional[OperationLogger] = None
    ):
        """初始化组件

        Args:
            repository: 分析结果仓库
            parent: 父组件
            operation_logger: 操作日志记录器
        """
        super().__init__(parent)

        self._repository = repository
        self._operation_logger = operation_logger
        self._logger = get_logger()

        # 当前筛选条件
        self._current_filter: Dict[str, Any] = {}

        self._setup_ui()
        self._load_results()

    def _setup_ui(self):
        """设置UI"""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        # 筛选区域
        filter_group = QGroupBox("筛选条件")
        filter_layout = QHBoxLayout()

        # 威胁等级筛选
        filter_layout.addWidget(QLabel("威胁等级:"))
        self._threat_combo = QComboBox()
        self._threat_combo.addItems(["全部", "无", "低", "中", "高", "严重"])
        self._threat_combo.currentIndexChanged.connect(self._on_filter_changed)
        filter_layout.addWidget(self._threat_combo)

        # 状态筛选
        filter_layout.addWidget(QLabel("状态:"))
        self._status_combo = QComboBox()
        self._status_combo.addItems(["全部", "完成", "失败", "跳过"])
        self._status_combo.currentIndexChanged.connect(self._on_filter_changed)
        filter_layout.addWidget(self._status_combo)

        # 日期筛选
        filter_layout.addWidget(QLabel("日期:"))
        self._date_edit = QDateEdit()
        self._date_edit.setDate(QDate.currentDate().addDays(-7))
        self._date_edit.setCalendarPopup(True)
        self._date_edit.dateChanged.connect(self._on_filter_changed)
        filter_layout.addWidget(self._date_edit)

        # 只显示有威胁的
        self._threat_only_check = QCheckBox("仅显示威胁")
        self._threat_only_check.stateChanged.connect(self._on_filter_changed)
        filter_layout.addWidget(self._threat_only_check)

        filter_layout.addStretch()

        # 全选按钮
        self._select_all_btn = QPushButton("全选")
        self._select_all_btn.clicked.connect(self._on_select_all)
        filter_layout.addWidget(self._select_all_btn)

        # 取消全选按钮
        self._deselect_all_btn = QPushButton("取消全选")
        self._deselect_all_btn.clicked.connect(self._on_deselect_all)
        filter_layout.addWidget(self._deselect_all_btn)

        # 删除按钮
        self._delete_btn = QPushButton("删除选中")
        self._delete_btn.setEnabled(False)
        self._delete_btn.clicked.connect(self._on_delete_selected)
        filter_layout.addWidget(self._delete_btn)

        # 导出按钮
        self._export_btn = QToolButton()
        self._export_btn.setText("导出")
        self._export_btn.setPopupMode(QToolButton.InstantPopup)
        self._export_menu = QMenu(self)
        self._export_menu.addAction("导出选中项为 CSV...", lambda: self._export_selected("csv"))
        self._export_menu.addAction("导出选中项为 JSON...", lambda: self._export_selected("json"))
        self._export_menu.addAction("导出选中项为 Markdown...", lambda: self._export_selected("markdown"))
        self._export_menu.addSeparator()
        self._export_menu.addAction("导出全部为 CSV...", lambda: self._export_all("csv"))
        self._export_menu.addAction("导出全部为 JSON...", lambda: self._export_all("json"))
        self._export_menu.addAction("导出全部为 Markdown...", lambda: self._export_all("markdown"))
        self._export_btn.setMenu(self._export_menu)
        filter_layout.addWidget(self._export_btn)

        # 刷新按钮
        self._refresh_btn = QPushButton("刷新")
        self._refresh_btn.clicked.connect(self._load_results)
        filter_layout.addWidget(self._refresh_btn)

        filter_group.setLayout(filter_layout)
        layout.addWidget(filter_group)

        # 分割器：表格和详情
        splitter = QSplitter(Qt.Vertical)

        # 结果表格
        self._results_table = AnalysisResultsTable()
        splitter.addWidget(self._results_table)

        # 详情面板
        self._detail_panel = AnalysisDetailPanel()
        splitter.addWidget(self._detail_panel)

        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 1)

        layout.addWidget(splitter)

        # 状态栏
        status_layout = QHBoxLayout()
        self._count_label = QLabel("共 0 条结果")
        self._progress_bar = QProgressBar()
        self._progress_bar.setVisible(False)
        status_layout.addWidget(self._count_label)
        status_layout.addStretch()
        status_layout.addWidget(self._progress_bar)
        layout.addLayout(status_layout)

        # 连接信号
        self._results_table.selection_changed.connect(self._detail_panel.show_result)
        self._results_table.selection_count_changed.connect(self._on_selection_count_changed)

    def _on_selection_count_changed(self, count: int) -> None:
        """处理选中项数量变化

        Args:
            count: 选中的数量
        """
        self._delete_btn.setEnabled(count > 0)
        if count > 0:
            self._delete_btn.setText(f"删除选中 ({count})")
        else:
            self._delete_btn.setText("删除选中")

    def _on_select_all(self) -> None:
        """全选所有结果"""
        self._results_table.select_all_rows()

    def _on_deselect_all(self) -> None:
        """取消全选"""
        self._results_table.deselect_all_rows()

    def _on_delete_selected(self) -> None:
        """删除选中的分析结果"""
        selected_ids = self._results_table.get_selected_ids()
        if not selected_ids:
            return

        # 确认对话框
        reply = QMessageBox.question(
            self,
            "确认删除",
            f"确定要删除选中的 {len(selected_ids)} 条分析结果吗？\n\n此操作无法撤销。",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )

        if reply == QMessageBox.Yes:
            try:
                # 批量删除
                deleted_count = 0
                for result_id in selected_ids:
                    if self._repository.delete_result(result_id):
                        deleted_count += 1

                if deleted_count > 0:
                    self._logger.info(f"删除分析结果 | count={deleted_count}", "AnalysisResultsWidget")
                    QMessageBox.information(
                        self,
                        "删除成功",
                        f"成功删除 {deleted_count} 条分析结果。"
                    )
                    # 重新加载结果
                    self._load_results()
                else:
                    QMessageBox.warning(
                        self,
                        "删除失败",
                        "没有删除任何结果。"
                    )

            except Exception as e:
                self._logger.error(f"删除分析结果失败: {e}", "AnalysisResultsWidget")
                QMessageBox.critical(
                    self,
                    "删除失败",
                    f"删除失败: {e}"
                )

    def _on_filter_changed(self):
        """处理筛选条件变化"""
        self._load_results()

    def _load_results(self) -> None:
        """加载分析结果"""
        try:
            # 获取筛选条件
            threat_level = self._threat_combo.currentText()
            status = self._status_combo.currentText()
            start_date = self._date_edit.date().toPyDate()
            threat_only = self._threat_only_check.isChecked()

            # 构建查询参数
            query_params = {
                "start_time": datetime.combine(start_date, datetime.min.time()),
                "limit": 500,
            }

            # 威胁等级筛选 - 注意：AnalysisRepository.get_results() 不支持 min_threat_level
            # 需要通过 has_threat 筛选，然后在前端过滤具体等级
            if threat_only or threat_level != "全部":
                query_params["has_threat"] = True

            # 状态筛选
            if status != "全部":
                status_map = {
                    "完成": AnalysisStatus.COMPLETED,
                    "失败": AnalysisStatus.FAILED,
                    "跳过": AnalysisStatus.SKIPPED,
                }
                query_params["status"] = status_map.get(status)

            # 执行查询
            all_results = self._repository.get_results(**query_params)

            # 前端过滤威胁等级（因为数据库不支持）
            if threat_level != "全部":
                threat_map = {
                    "无": ThreatLevel.NONE,
                    "低": ThreatLevel.LOW,
                    "中": ThreatLevel.MEDIUM,
                    "高": ThreatLevel.HIGH,
                    "严重": ThreatLevel.CRITICAL,
                }
                target_level = threat_map.get(threat_level)
                if target_level is not None:
                    results = [
                        r for r in all_results
                        if r.threat_info and r.threat_info.threat_level == target_level
                    ]
                else:
                    results = all_results
            else:
                results = all_results

            # 更新表格
            self._results_table.load_results(results)
            self._count_label.setText(f"共 {len(results)} 条结果")
            self.result_count_changed.emit(len(results))

            # 记录操作日志
            if self._operation_logger:
                self._operation_logger.log_action(
                    window_name="AnalysisResultsWidget",
                    action=OperationType.FILTER_CHANGE,
                    details={
                        "threat_level": threat_level,
                        "status": status,
                        "start_date": start_date.isoformat(),
                        "threat_only": threat_only,
                        "result_count": len(results),
                    },
                    ui_state={
                        "threat_level": threat_level,
                        "status": status,
                        "start_date": start_date.isoformat(),
                        "threat_only": threat_only,
                    }
                )

            self._logger.debug(f"加载分析结果: {len(results)} 条", "AnalysisResultsWidget")

        except Exception as e:
            self._logger.error(f"加载分析结果失败: {e}", "AnalysisResultsWidget", exc=e)
            QMessageBox.warning(self, "加载失败", f"加载分析结果失败: {e}")

    def refresh(self) -> None:
        """刷新数据"""
        self._load_results()

    def get_statistics(self) -> Dict[str, Any]:
        """获取统计信息

        Returns:
            统计信息字典
        """
        try:
            return self._repository.get_statistics(
                start_time=datetime.now().replace(hour=0, minute=0, second=0)
            )
        except Exception as e:
            self._logger.error(f"获取统计失败: {e}", "AnalysisResultsWidget")
            return {}

    def _export_selected(self, format: str) -> None:
        """导出选中的分析结果

        Args:
            format: 导出格式 (csv/json/markdown)
        """
        selected_ids = self._results_table.get_selected_ids()
        if not selected_ids:
            QMessageBox.information(self, "提示", "请先选择要导出的分析结果")
            return

        # 从当前结果中筛选选中的
        selected_results = [
            r for r in self._results_table._results
            if r.id in selected_ids
        ]

        self._do_export(selected_results, format, True)

    def _export_all(self, format: str) -> None:
        """导出全部分析结果

        Args:
            format: 导出格式 (csv/json/markdown)
        """
        all_results = list(self._results_table._results)
        if not all_results:
            QMessageBox.information(self, "提示", "当前没有可导出的分析结果")
            return

        self._do_export(all_results, format, False)

    def _do_export(self, results: List[AnalysisResult], format: str, is_selected: bool) -> None:
        """执行导出操作

        Args:
            results: 要导出的结果列表
            format: 导出格式 (csv/json/markdown)
            is_selected: 是否为选中项导出
        """
        # 获取保存路径
        file_path = self._get_export_file_path(format, is_selected)
        if not file_path:
            return

        try:
            # 获取当前筛选条件
            filter_info = self._get_current_filter_info()

            # 格式化数据
            content = self._format_export_content(results, format, filter_info)

            # 写入文件
            Path(file_path).write_text(content, encoding='utf-8')

            # 记录日志
            self._log_export_success(file_path, format, results, is_selected)

            QMessageBox.information(
                self,
                "导出成功",
                f"分析结果已导出到:\n{file_path}"
            )

        except Exception as e:
            self._handle_export_error(e)

    def _get_export_file_path(self, format: str, is_selected: bool) -> Optional[str]:
        """获取导出文件路径

        Args:
            format: 导出格式
            is_selected: 是否为选中项导出

        Returns:
            文件路径，用户取消时返回 None
        """
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        selection = "selected" if is_selected else "all"
        ext_map = {"csv": "csv", "json": "json", "markdown": "md"}
        filter_map = {
            "csv": "CSV Files (*.csv)",
            "json": "JSON Files (*.json)",
            "markdown": "Markdown Files (*.md)"
        }

        default_name = f"analysis_results_{selection}_{timestamp}.{ext_map[format]}"

        file_path, _ = QFileDialog.getSaveFileName(
            self,
            f"导出分析结果 ({format.upper()})",
            default_name,
            filter_map[format]
        )
        return file_path

    def _get_current_filter_info(self) -> Dict[str, str]:
        """获取当前筛选条件

        Returns:
            筛选条件字典
        """
        return {
            "threat_level": self._threat_combo.currentText(),
            "status": self._status_combo.currentText(),
            "start_date": self._date_edit.date().toString("yyyy-MM-dd"),
        }

    def _format_export_content(
        self,
        results: List[AnalysisResult],
        format: str,
        filter_info: Dict[str, str]
    ) -> str:
        """格式化导出内容

        Args:
            results: 分析结果列表
            format: 导出格式
            filter_info: 筛选条件

        Returns:
            格式化后的内容字符串
        """
        if format == "csv":
            return AnalysisExportFormatter.to_csv(results)
        elif format == "json":
            return AnalysisExportFormatter.to_json(results, filter_info)
        else:  # markdown
            return AnalysisExportFormatter.to_markdown(results, filter_info)

    def _log_export_success(
        self,
        file_path: str,
        format: str,
        results: List[AnalysisResult],
        is_selected: bool
    ) -> None:
        """记录导出成功日志

        Args:
            file_path: 导出文件路径
            format: 导出格式
            results: 导出的结果列表
            is_selected: 是否为选中项导出
        """
        file_name = Path(file_path).name
        selection = "selected" if is_selected else "all"

        # 应用日志
        log_ui_action("AnalysisResultsWidget", "导出分析结果", {
            "format": format.upper(),
            "file": file_name,
            "count": len(results),
            "selection": selection
        })

        # 操作日志
        if self._operation_logger:
            self._operation_logger.log_action(
                window_name="AnalysisResultsWidget",
                action=OperationType.BUTTON_CLICK,
                details={
                    "action": "export_analysis",
                    "format": format.upper(),
                    "file": file_name,
                    "count": len(results),
                    "selection": selection
                },
                ui_state=self._operation_logger.get_ui_snapshot(self)
            )

        self._logger.info(
            f"导出分析结果 | format={format.upper()}, count={len(results)}, "
            f"file={file_name}",
            "AnalysisResultsWidget"
        )

    def _handle_export_error(self, error: Exception) -> None:
        """处理导出错误

        Args:
            error: 异常对象
        """
        log_ui_error("AnalysisResultsWidget", "导出分析结果", str(error), error)
        self._logger.error(
            f"导出分析结果失败: {error}",
            "AnalysisResultsWidget",
            exc=error
        )
        QMessageBox.critical(
            self,
            "导出失败",
            f"导出失败: {error}"
        )
