# -*- coding: utf-8 -*-
"""事件筛选面板组件

提供事件列表的筛选控制面板，包括日志源选择、级别多选等功能。
"""

import sys
from pathlib import Path
from typing import List, Optional, Tuple

# 添加项目根目录到路径
_project_root = Path(__file__).resolve().parents[3]
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QComboBox, QPushButton, QCheckBox, QGroupBox,
    QButtonGroup, QScrollArea, QFrame
)
from PyQt5.QtCore import Qt, pyqtSignal

from src.models.event_level import EventLevel
from src.models.event_source import EventSource
from src.models.filter_state import FilterState
from src.agent.app_logger import get_logger, log_ui_action, log_ui_state
from src.agent.operation_logger import OperationLogger, OperationType
from typing import Optional


class EventFilterPanel(QWidget):
    """事件筛选面板

    提供事件列表的筛选控制：
    - 日志源单选下拉框
    - 级别多选复选框组
    - 全选/清空按钮
    - 时间范围选择

    信号:
        filter_changed: 筛选条件变化时发射
    """

    # 信号定义
    filter_changed = pyqtSignal()

    def __init__(self, parent=None, operation_logger: Optional[OperationLogger] = None):
        """初始化筛选面板

        Args:
            parent: 父组件
            operation_logger: 操作日志记录器
        """
        super().__init__(parent)

        self._logger = get_logger()
        self._filter_state = FilterState.get_default()
        self._operation_logger = operation_logger

        # 级别复选框映射
        self._level_checkboxes: dict[EventLevel, QCheckBox] = {}

        self._setup_ui()
        self._connect_signals()

        self._logger.debug("筛选面板已初始化", "FilterPanel")

    def _setup_ui(self):
        """设置UI"""
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(8, 8, 8, 8)
        main_layout.setSpacing(8)

        # 日志源选择组
        source_group = self._create_source_group()
        main_layout.addWidget(source_group)

        # 级别选择组
        level_group = self._create_level_group()
        main_layout.addWidget(level_group)

        # 时间范围选择组
        time_group = self._create_time_group()
        main_layout.addWidget(time_group)

        # 采集条数组
        count_group = self._create_count_group()
        main_layout.addWidget(count_group)

        main_layout.addStretch()

    def _create_source_group(self) -> QGroupBox:
        """创建日志源选择组

        Returns:
            QGroupBox: 日志源选择组
        """
        group = QGroupBox("日志源")
        layout = QVBoxLayout()

        # 日志源下拉框
        self._source_combo = QComboBox()
        self._source_combo.addItems([
            "应用程序 (Application)",
            "系统 (System)",
            "安全 (Security)",
            "安装 (Setup)"
        ])
        self._source_combo.setCurrentIndex(0)  # 默认 Application

        layout.addWidget(self._source_combo)
        group.setLayout(layout)

        return group

    def _create_level_group(self) -> QGroupBox:
        """创建级别选择组

        Returns:
            QGroupBox: 级别选择组
        """
        group = QGroupBox("事件级别")
        layout = QVBoxLayout()

        # 创建滚动区域（以防级别过多）
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setMaximumHeight(150)

        scroll_content = QWidget()
        scroll_layout = QVBoxLayout(scroll_content)
        scroll_layout.setContentsMargins(0, 0, 0, 0)
        scroll_layout.setSpacing(4)

        # 创建级别复选框（除Verbose外默认全选）
        default_levels = EventLevel.get_default_levels()

        for level in EventLevel.get_all_levels():
            checkbox = QCheckBox(level.zh_name)
            checkbox.setChecked(level in default_levels)

            # 设置颜色指示
            color_style = (
                f"QCheckBox {{ color: {level.color}; }}"
                f"QCheckBox::indicator {{ "
                f"width: 16px; height: 16px; }}"
            )
            checkbox.setStyleSheet(color_style)

            self._level_checkboxes[level] = checkbox
            scroll_layout.addWidget(checkbox)

        scroll.setWidget(scroll_content)
        layout.addWidget(scroll)

        # 操作按钮
        button_layout = QHBoxLayout()

        self._select_all_btn = QPushButton("全选")
        self._select_all_btn.clicked.connect(self._select_all_levels)
        button_layout.addWidget(self._select_all_btn)

        self._clear_levels_btn = QPushButton("清空")
        self._clear_levels_btn.clicked.connect(self._clear_all_levels)
        button_layout.addWidget(self._clear_levels_btn)

        layout.addLayout(button_layout)
        group.setLayout(layout)

        return group

    def _create_time_group(self) -> QGroupBox:
        """创建时间范围选择组

        Returns:
            QGroupBox: 时间范围选择组
        """
        group = QGroupBox("时间范围")
        layout = QVBoxLayout()

        # 预设时间范围
        self._time_range_combo = QComboBox()
        self._time_range_combo.addItems([
            "全部时间",
            "最近 1 小时",
            "最近 6 小时",
            "最近 1 天",
            "最近 3 天",
            "最近 7 天",
            "最近 14 天",
            "最近 30 天",
            "最近 90 天",
            "自定义"
        ])
        self._time_range_combo.setCurrentIndex(0)  # 默认全部时间
        layout.addWidget(self._time_range_combo)

        group.setLayout(layout)

        return group

    def _create_count_group(self) -> QGroupBox:
        """创建采集条数组

        Returns:
            QGroupBox: 采集条数组
        """
        group = QGroupBox("采集条数")
        layout = QVBoxLayout()

        # 最大条数下拉框
        self._max_count_combo = QComboBox()
        self._max_count_combo.addItems([
            "50 条",
            "100 条",
            "200 条",
            "500 条",
            "1000 条",
            "全部"
        ])
        self._max_count_combo.setCurrentIndex(1)  # 默认100条
        self._max_count_combo.setToolTip("查询的最大事件条数（按时间倒序，最近的N条）")

        layout.addWidget(self._max_count_combo)

        group.setLayout(layout)

        return group

    def _connect_signals(self):
        """连接信号"""
        self._source_combo.currentIndexChanged.connect(self._on_filter_changed)
        self._time_range_combo.currentIndexChanged.connect(self._on_filter_changed)
        self._max_count_combo.currentIndexChanged.connect(self._on_filter_changed)

        # 连接级别复选框信号
        for checkbox in self._level_checkboxes.values():
            checkbox.stateChanged.connect(self._on_filter_changed)

    def _on_filter_changed(self):
        """筛选条件变化处理"""
        state = self.get_filter_state()

        # 使用 AppLogger 记录
        log_ui_action("EventFilterPanel", "筛选条件变化", {
            "source": state.selected_source,
            "levels": state.selected_levels,
            "days": state.date_range_days
        }, "FilterPanel")

        # 使用 OperationLogger 记录（如果可用）
        if self._operation_logger:
            self._operation_logger.log_action(
                window_name="EventFilterPanel",
                action=OperationType.FILTER_CHANGE,
                details={
                    "source": state.selected_source,
                    "levels": state.selected_levels,
                    "days": state.date_range_days
                },
                ui_state=self._operation_logger.get_ui_snapshot(self)
            )

        self.filter_changed.emit()

    def _select_all_levels(self):
        """全选所有级别"""
        for checkbox in self._level_checkboxes.values():
            checkbox.setChecked(True)
        log_ui_action("EventFilterPanel", "全选级别", {"count": len(self._level_checkboxes)}, "FilterPanel")
        self._on_filter_changed()

    def _clear_all_levels(self):
        """清空所有级别选择"""
        for checkbox in self._level_checkboxes.values():
            checkbox.setChecked(False)
        log_ui_action("EventFilterPanel", "清空级别", {}, "FilterPanel")
        self._on_filter_changed()

    def get_filter_state(self) -> FilterState:
        """获取当前筛选状态

        Returns:
            FilterState: 当前筛选状态
        """
        # 获取选中的日志源
        source_index = self._source_combo.currentIndex()
        sources = [EventSource.APPLICATION, EventSource.SYSTEM,
                   EventSource.SECURITY, EventSource.SETUP]
        selected_source = sources[source_index].channel_name if 0 <= source_index < len(sources) else "Application"

        # 获取选中的级别
        selected_levels: List[str] = []
        for level, checkbox in self._level_checkboxes.items():
            if checkbox.isChecked():
                selected_levels.append(level.en_name)

        # 获取时间范围（天数）
        time_range_index = self._time_range_combo.currentIndex()
        time_range_days_map = {
            0: 0,         # 全部时间
            1: 1 / 24,    # 1小时
            2: 6 / 24,    # 6小时
            3: 1,         # 1天
            4: 3,         # 3天
            5: 7,         # 7天
            6: 14,        # 14天
            7: 30,        # 30天
            8: 90,        # 90天
            9: 7,         # 自定义（暂时默认7天）
        }
        date_range_days = int(time_range_days_map.get(time_range_index, 7))

        # 获取最大条数
        max_count_map = {
            0: 50,     # 50条
            1: 100,    # 100条
            2: 200,    # 200条
            3: 500,    # 500条
            4: 1000,   # 1000条
            5: 0,      # 全部（0表示无限制）
        }
        max_count = max_count_map.get(self._max_count_combo.currentIndex(), 100)

        # 构建筛选状态
        state = FilterState(
            selected_source=selected_source,
            selected_levels=selected_levels,
            date_range_days=date_range_days,
            max_count=max_count
        )

        self._filter_state = state
        return state

    def set_filter_state(self, state: FilterState) -> None:
        """设置筛选状态

        Args:
            state: 要设置的筛选状态
        """
        self._filter_state = state

        # 记录加载的筛选状态
        log_ui_state("EventFilterPanel", {
            "source": state.selected_source,
            "levels": state.selected_levels,
            "days": state.date_range_days,
            "max_count": state.max_count,
            "keyword": state.keyword
        }, "FilterPanel")

        # 设置日志源
        # 阻塞信号，避免在设置过程中触发多次筛选变化事件
        self._source_combo.blockSignals(True)
        self._time_range_combo.blockSignals(True)
        self._max_count_combo.blockSignals(True)
        for checkbox in self._level_checkboxes.values():
            checkbox.blockSignals(True)

        try:
            # 设置日志源
            source = EventSource.from_channel(state.selected_source)
            if source:
                source_map = {
                    EventSource.APPLICATION: 0,
                    EventSource.SYSTEM: 1,
                    EventSource.SECURITY: 2,
                    EventSource.SETUP: 3,
                }
                index = source_map.get(source, 0)
                self._source_combo.setCurrentIndex(index)

            # 设置级别
            for level, checkbox in self._level_checkboxes.items():
                checkbox.setChecked(level.en_name in state.selected_levels)

            # 设置时间范围
            if state.date_range_days == 0:
                self._time_range_combo.setCurrentIndex(0)  # 全部时间
            elif state.date_range_days <= 1:
                self._time_range_combo.setCurrentIndex(3)  # 1天
            elif state.date_range_days <= 3:
                self._time_range_combo.setCurrentIndex(4)  # 3天
            elif state.date_range_days <= 7:
                self._time_range_combo.setCurrentIndex(5)  # 7天
            elif state.date_range_days <= 14:
                self._time_range_combo.setCurrentIndex(6)  # 14天
            elif state.date_range_days <= 30:
                self._time_range_combo.setCurrentIndex(7)  # 30天
            elif state.date_range_days <= 90:
                self._time_range_combo.setCurrentIndex(8)  # 90天
            else:
                self._time_range_combo.setCurrentIndex(9)  # 自定义

            # 设置最大条数
            max_count_index_map = {
                50: 0,
                100: 1,
                200: 2,
                500: 3,
                1000: 4,
                0: 5,    # 全部
            }
            max_count_index = max_count_index_map.get(state.max_count, 1)
            self._max_count_combo.setCurrentIndex(max_count_index)
        finally:
            # 恢复信号
            self._source_combo.blockSignals(False)
            self._time_range_combo.blockSignals(False)
            self._max_count_combo.blockSignals(False)
            for checkbox in self._level_checkboxes.values():
                checkbox.blockSignals(False)

    def get_selected_source(self) -> EventSource:
        """获取选中的日志源

        Returns:
            EventSource: 选中的日志源枚举
        """
        state = self.get_filter_state()
        source = EventSource.from_channel(state.selected_source)
        return source if source else EventSource.get_default_source()

    def get_selected_levels(self) -> Tuple[EventLevel, ...]:
        """获取选中的级别

        Returns:
            EventLevel元组: 选中的级别枚举
        """
        state = self.get_filter_state()
        return state.get_selected_level_enums()

    def get_time_range_days(self) -> int:
        """获取时间范围（天数）

        Returns:
            int: 时间范围天数
        """
        state = self.get_filter_state()
        return state.date_range_days
