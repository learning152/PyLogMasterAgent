# -*- coding: utf-8 -*-
"""事件列表组件模块

实现PyQt5事件列表组件，显示在主窗口的事件标签页中。
集成EventFilterPanel和EventQueryService。
支持复选框选择和批量删除操作。
"""

import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

# 添加项目根目录到路径
_project_root = Path(__file__).resolve().parents[2]
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QTableWidget, QTableWidgetItem, QHeaderView,
    QPushButton, QSplitter, QFrame, QMessageBox, QCheckBox
)
from PyQt5.QtCore import Qt, pyqtSignal, QTimer
from PyQt5.QtGui import QColor

from src.models.log_event import LogEvent
from src.models.filter_state import FilterState, FilterStateManager
from src.models.event_level import EventLevel
from src.repository.event_repository import EventRepository
from src.services.event_query_service import EventQueryService, QueryResult
from src.services.source_format_adapter import AdaptedEvent
from src.agent.app_logger import get_logger, log_ui_action, log_ui_error
from src.ui.events_widget.filter_panel import EventFilterPanel
from src.ui.window_state_manager import WindowStateManager
from src.ui.event_detail_dialog import EventDetailDialog


class EventsListWidget(QWidget):
    """事件列表组件

    在主窗口的事件标签页中显示事件列表。
    集成EventFilterPanel和EventQueryService。

    功能:
    - 筛选面板: 日志源选择、级别多选、时间范围
    - 事件表格: 显示筛选后的事件
    - 状态持久化: 自动保存/恢复筛选状态
    - 错误提示: 状态栏显示解析错误数量
    - 复选框选择: 支持全选、取消全选、批量删除
    """

    # 信号定义
    event_selected = pyqtSignal(object)  # 事件被选中
    selection_count_changed = pyqtSignal(int)  # 选中项数量变化

    def __init__(self, event_repository: EventRepository, parent=None):
        """初始化事件列表组件

        Args:
            event_repository: 事件仓库
            parent: 父组件
        """
        super().__init__(parent)

        self._event_repository = event_repository
        self._logger = get_logger()
        self._current_events: List[LogEvent] = []
        self._adapted_events: List[AdaptedEvent] = []
        self._last_query_result: Optional[QueryResult] = None
        # 复选框状态：行号 -> 是否选中
        self._checked_rows: Set[int] = set()

        # 创建查询服务
        self._query_service = EventQueryService(event_repository)

        # 筛选状态管理器
        self._filter_state_manager = FilterStateManager(
            config_path=Path("config/filter_state.yaml")
        )

        # 窗口状态管理器
        self._widget_state_manager = WindowStateManager()

        # 设置UI
        self._setup_ui()

        # 设置控件名称以便识别
        self._set_widget_names()

        self._connect_signals()
        self._load_filter_state()
        self._load_widget_config()
        self._load_events()

        self._logger.debug("事件列表组件已初始化", "EventsListWidget")

    def _setup_ui(self):
        """设置UI"""
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(5, 5, 5, 5)
        main_layout.setSpacing(5)

        # 使用分割器分隔筛选面板和事件表格
        splitter = QSplitter(Qt.Horizontal)
        splitter.setChildrenCollapsible(False)

        # 左侧筛选面板
        self._filter_panel = EventFilterPanel()
        self._filter_panel.setMinimumWidth(180)
        self._filter_panel.setMaximumWidth(250)
        splitter.addWidget(self._filter_panel)

        # 右侧事件列表
        right_widget = QWidget()
        right_layout = QVBoxLayout(right_widget)
        right_layout.setContentsMargins(0, 0, 0, 0)

        # 顶部工具栏
        toolbar = self._create_toolbar()
        right_layout.addLayout(toolbar)

        # 事件表格
        self._table = QTableWidget()
        # 增加一列用于复选框
        self._table.setColumnCount(7)
        self._table.setHorizontalHeaderLabels([
            "选择", "时间", "级别", "事件ID", "来源", "计算机", "消息"
        ])

        header = self._table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)  # 复选框列
        header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(6, QHeaderView.Stretch)

        self._table.setSelectionBehavior(QTableWidget.SelectRows)
        self._table.setEditTriggers(QTableWidget.NoEditTriggers)
        self._table.setSelectionMode(QTableWidget.SingleSelection)
        self._table.itemSelectionChanged.connect(self._on_selection_changed)
        self._table.setAlternatingRowColors(True)
        # 连接单元格点击信号（用于点击整行切换复选框）
        self._table.cellClicked.connect(self._on_cell_clicked)
        # 连接双击信号（用于显示事件详情）
        self._table.cellDoubleClicked.connect(self._on_cell_double_clicked)

        right_layout.addWidget(self._table)

        # 底部状态栏
        status_bar = self._create_status_bar()
        right_layout.addLayout(status_bar)

        splitter.addWidget(right_widget)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)

        main_layout.addWidget(splitter)

    def _set_widget_names(self) -> None:
        """设置控件名称以便状态管理器识别"""
        self._table.setObjectName("events_table")
        # 分割器在 _setup_ui 中创建，需要在那里设置名称
        # 这里我们通过 findChildren 获取并设置
        for splitter in self.findChildren(QSplitter):
            if splitter.objectName() == "":
                splitter.setObjectName("events_splitter")

    def _create_toolbar(self) -> QHBoxLayout:
        """创建工具栏

        Returns:
            QHBoxLayout: 工具栏布局
        """
        toolbar = QHBoxLayout()

        refresh_button = QPushButton("刷新")
        refresh_button.clicked.connect(self._load_events)
        toolbar.addWidget(refresh_button)

        export_button = QPushButton("导出")
        export_button.clicked.connect(self._export_events)
        toolbar.addWidget(export_button)

        toolbar.addStretch()

        # 全选按钮
        self._select_all_btn = QPushButton("全选")
        self._select_all_btn.clicked.connect(self._on_select_all)
        toolbar.addWidget(self._select_all_btn)

        # 取消全选按钮
        self._deselect_all_btn = QPushButton("取消全选")
        self._deselect_all_btn.clicked.connect(self._on_deselect_all)
        toolbar.addWidget(self._deselect_all_btn)

        # 删除按钮
        self._delete_btn = QPushButton("删除选中")
        self._delete_btn.setEnabled(False)
        self._delete_btn.clicked.connect(self._on_delete_selected)
        toolbar.addWidget(self._delete_btn)

        return toolbar

    def _create_status_bar(self) -> QHBoxLayout:
        """创建状态栏

        Returns:
            QHBoxLayout: 状态栏布局
        """
        status_layout = QHBoxLayout()

        # 事件计数
        self._count_label = QLabel("共 0 条事件")
        status_layout.addWidget(self._count_label)

        # 查询耗时
        self._time_label = QLabel("")
        status_layout.addWidget(self._time_label)

        # 解析错误提示
        self._error_label = QLabel("")
        self._error_label.setStyleSheet("color: #F44336;")
        status_layout.addWidget(self._error_label)

        status_layout.addStretch()

        return status_layout

    def _connect_signals(self):
        """连接信号"""
        self._filter_panel.filter_changed.connect(self._on_filter_changed)
        self.selection_count_changed.connect(self._on_selection_count_changed)

    def _load_filter_state(self):
        """加载筛选状态"""
        try:
            state = self._filter_state_manager.load()
            self._filter_panel.set_filter_state(state)
            self._logger.debug("筛选状态已加载", "EventsListWidget")
        except Exception as e:
            self._logger.warning(f"加载筛选状态失败: {e}", "EventsListWidget")

    def _save_filter_state(self):
        """保存筛选状态"""
        try:
            state = self._filter_panel.get_filter_state()
            self._filter_state_manager.save(state)
            self._logger.debug("筛选状态已保存", "EventsListWidget")
        except Exception as e:
            self._logger.warning(f"保存筛选状态失败: {e}", "EventsListWidget")

    def _load_widget_config(self) -> None:
        """加载Widget配置（表格列宽、分割器位置）"""
        try:
            self._widget_state_manager.load_and_apply("events_list", self)
            self._logger.debug("事件列表Widget配置已加载", "EventsListWidget")
        except Exception as e:
            self._logger.warning(f"加载事件列表Widget配置失败: {e}", "EventsListWidget")

    def _save_widget_config(self) -> None:
        """保存Widget配置（表格列宽、分割器位置）"""
        try:
            self._widget_state_manager.save_state_from_widget(self, "events_list")
            self._logger.debug("事件列表Widget配置已保存", "EventsListWidget")
        except Exception as e:
            self._logger.warning(f"保存事件列表Widget配置失败: {e}", "EventsListWidget")

    def _on_filter_changed(self):
        """筛选条件变化处理"""
        # 延迟执行，避免频繁查询
        QTimer.singleShot(300, self._load_events)

    def _load_events(self):
        """加载事件数据"""
        try:
            # 获取筛选状态
            state = self._filter_panel.get_filter_state()

            # 执行查询
            self._last_query_result = self._query_service.query_by_state(state)

            # 更新显示
            self._current_events = self._last_query_result.events
            self._adapted_events = self._last_query_result.adapted_events
            self._update_table()
            self._update_status_bar()

            # 保存筛选状态
            self._save_filter_state()

            # 记录加载结果
            log_ui_action("EventsListWidget", "加载数据", {
                "source": state.selected_source,
                "days": state.date_range_days,
                "filtered_count": self._last_query_result.filtered_count,
                "total_count": self._last_query_result.total_count,
                "parse_errors": self._last_query_result.parse_errors,
                "time_ms": self._last_query_result.execution_time_ms
            }, "EventsListWidget")

        except Exception as e:
            log_ui_error("EventsListWidget", "加载数据", str(e), e)
            self._logger.error(f"加载事件失败: {e}", "EventsListWidget", exc=e)
            self._count_label.setText(f"加载失败: {e}")

    def _update_table(self):
        """更新表格显示"""
        self._table.setRowCount(0)
        self._checked_rows.clear()  # 清空选中状态

        for i, adapted in enumerate(self._adapted_events):
            event = adapted.original
            row = self._table.rowCount()
            self._table.insertRow(row)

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
            self._table.setCellWidget(row, 0, checkbox_widget)

            # 时间
            self._table.setItem(row, 1, QTableWidgetItem(
                event.timestamp.strftime("%Y-%m-%d %H:%M:%S") if event.timestamp else "-"
            ))

            # 级别（使用适配后的显示名称和颜色）
            level_item = QTableWidgetItem(adapted.level_display_name)
            level_color = QColor(adapted.level_color)
            level_item.setForeground(level_color)
            self._table.setItem(row, 2, level_item)

            # 事件ID
            self._table.setItem(row, 3, QTableWidgetItem(str(event.event_id)))

            # 来源
            source_text = event.source or "-"
            self._table.setItem(row, 4, QTableWidgetItem(source_text))

            # 计算机
            computer_text = event.computer or "-"
            self._table.setItem(row, 5, QTableWidgetItem(computer_text))

            # 消息
            message = (event.description or "")[:100]
            if len(event.description or "") > 100:
                message += "..."
            self._table.setItem(row, 6, QTableWidgetItem(message))

    def _update_status_bar(self):
        """更新状态栏"""
        if self._last_query_result is None:
            return

        # 事件计数
        self._count_label.setText(f"共 {self._last_query_result.filtered_count} 条事件")

        # 查询耗时
        if isinstance(self._last_query_result.execution_time_ms, (int, float)) and self._last_query_result.execution_time_ms > 0:
            self._time_label.setText(f"耗时 {self._last_query_result.execution_time_ms}ms")
        else:
            self._time_label.setText("")

        # 解析错误
        if isinstance(self._last_query_result.parse_errors, int) and self._last_query_result.parse_errors > 0:
            self._error_label.setText(
                f"⚠ {self._last_query_result.parse_errors} 条解析错误，详见操作日志"
            )
        # 空结果提示
        elif (self._last_query_result.filtered_count == 0 and
              isinstance(self._last_query_result.total_count, int) and
              self._last_query_result.total_count > 0):
            # 有数据但查询为空，可能是筛选条件不匹配
            state = self._filter_panel.get_filter_state()
            self._error_label.setText(
                f"ℹ 数据库有 {self._last_query_result.total_count} 条事件，"
                f"但当前筛选条件({state.selected_source}, {state.date_range_days}天)无匹配结果"
            )
            self._logger.warning(
                f"查询返回空结果: total={self._last_query_result.total_count}, "
                f"filter_source={state.selected_source}, days={state.date_range_days}",
                "EventsListWidget"
            )
        else:
            self._error_label.setText("")

    def _on_selection_changed(self):
        """选择变化处理"""
        row = self._table.currentRow()
        if row >= 0 and row < len(self._current_events):
            self.event_selected.emit(self._current_events[row])

    def _export_events(self):
        """导出事件列表"""
        try:
            if not self._current_events:
                QMessageBox.information(self, "导出", "当前没有可导出的事件。")
                return

            from datetime import datetime
            filename = f"events_export_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
            filepath = Path("exports") / filename
            filepath.parent.mkdir(parents=True, exist_ok=True)

            with open(filepath, "w", encoding="utf-8-sig") as f:
                # CSV 头部
                f.write("时间,级别,事件ID,来源,计算机,消息\n")

                # 数据行
                for adapted in self._adapted_events:
                    event = adapted.original
                    row = [
                        event.timestamp.strftime("%Y-%m-%d %H:%M:%S") if event.timestamp else "",
                        adapted.level_display_name,
                        str(event.event_id),
                        event.source or "",
                        event.computer or "",
                        (event.description or "").replace("\n", " ").replace(",", ";")
                    ]
                    f.write(",".join(f'"{v}"' for v in row) + "\n")

            QMessageBox.information(
                self,
                "导出成功",
                f"事件已导出到:\n{filepath}"
            )
            log_ui_action("EventsListWidget", "导出CSV", {
                "filepath": str(filepath.name),
                "count": len(self._current_events)
            }, "EventsListWidget")

        except Exception as e:
            log_ui_error("EventsListWidget", "导出CSV", str(e), e)
            QMessageBox.critical(
                self,
                "导出失败",
                f"导出事件时出错:\n{e}"
            )
            self._logger.error(f"导出事件失败: {e}", "EventsListWidget", exc=e)

    def refresh(self):
        """刷新事件列表"""
        self._load_events()

    def get_filter_panel(self) -> EventFilterPanel:
        """获取筛选面板

        Returns:
            EventFilterPanel: 筛选面板实例
        """
        return self._filter_panel

    def get_current_events(self) -> List[LogEvent]:
        """获取当前显示的事件列表

        Returns:
            List[LogEvent]: 当前事件列表
        """
        return self._current_events

    # ===== 复选框管理方法 =====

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
        if column != 0 and 0 <= row < len(self._adapted_events):
            self._toggle_row_checkbox(row)

    def _on_cell_double_clicked(self, row: int, column: int) -> None:
        """处理单元格双击事件

        双击任意列都会打开事件详情对话框。

        Args:
            row: 行号
            column: 列号
        """
        if 0 <= row < len(self._current_events):
            event = self._current_events[row]
            dialog = EventDetailDialog(event, self)
            dialog.exec_()
            log_ui_action("EventsListWidget", "双击查看详情", {
                "event_id": event.event_id,
                "db_id": event.db_id
            }, "EventsListWidget")

    def _toggle_row_checkbox(self, row: int) -> None:
        """切换指定行的复选框状态

        Args:
            row: 行号
        """
        container = self._table.cellWidget(row, 0)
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

    def select_all_rows(self) -> None:
        """全选所有行"""
        if not self._adapted_events:
            return

        self._checked_rows.clear()
        self._checked_rows.update(range(len(self._adapted_events)))

        # 更新所有行的复选框显示
        for row in range(len(self._adapted_events)):
            container = self._table.cellWidget(row, 0)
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
        for row in range(len(self._adapted_events)):
            container = self._table.cellWidget(row, 0)
            if container:
                checkbox = container.findChild(QCheckBox)
                if checkbox:
                    checkbox.blockSignals(True)
                    checkbox.setChecked(False)
                    checkbox.blockSignals(False)

        self.selection_count_changed.emit(0)

    def get_selected_db_ids(self) -> List[int]:
        """获取选中行的数据库ID列表

        Returns:
            选中事件的数据库ID列表
        """
        return [
            self._current_events[row].db_id
            for row in self._checked_rows
            if 0 <= row < len(self._current_events)
        ]

    def get_selected_count(self) -> int:
        """获取选中的行数

        Returns:
            选中的行数
        """
        return len(self._checked_rows)

    def clear_selection(self) -> None:
        """清除所有选择"""
        self._checked_rows.clear()
        for row in range(len(self._adapted_events)):
            container = self._table.cellWidget(row, 0)
            if container:
                checkbox = container.findChild(QCheckBox)
                if checkbox:
                    checkbox.blockSignals(True)
                    checkbox.setChecked(False)
                    checkbox.blockSignals(False)

        self.selection_count_changed.emit(0)

    # ===== 工具栏按钮处理 =====

    def _on_select_all(self) -> None:
        """全选所有事件"""
        self.select_all_rows()

    def _on_deselect_all(self) -> None:
        """取消全选"""
        self.deselect_all_rows()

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

    def _on_delete_selected(self) -> None:
        """删除选中的事件"""
        selected_ids = self.get_selected_db_ids()
        if not selected_ids:
            return

        # 确认对话框
        reply = QMessageBox.question(
            self,
            "确认删除",
            f"确定要删除选中的 {len(selected_ids)} 条事件吗？\n\n此操作无法撤销。",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )

        if reply == QMessageBox.Yes:
            try:
                # 批量删除
                deleted_count = self._event_repository.delete_events(selected_ids)

                if deleted_count > 0:
                    self._logger.info(f"删除事件 | count={deleted_count}", "EventsListWidget")
                    log_ui_action("EventsListWidget", "删除事件", {
                        "count": deleted_count
                    }, "EventsListWidget")

                    QMessageBox.information(
                        self,
                        "删除成功",
                        f"成功删除 {deleted_count} 条事件。"
                    )
                    # 重新加载事件列表
                    self._load_events()
                else:
                    QMessageBox.warning(
                        self,
                        "删除失败",
                        "没有删除任何事件。"
                    )

            except Exception as e:
                self._logger.error(f"删除事件失败: {e}", "EventsListWidget", exc=e)
                log_ui_error("EventsListWidget", "删除事件", str(e), e)
                QMessageBox.critical(
                    self,
                    "删除失败",
                    f"删除失败: {e}"
                )
