# -*- coding: utf-8 -*-
"""监控仪表盘模块

实现PyQt5监控仪表盘，包含实时统计、趋势图表、告警列表等功能。
"""

from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel,
    QGroupBox, QScrollArea, QTableWidget, QTableWidgetItem,
    QHeaderView, QFrame, QPushButton, QSizePolicy, QToolButton,
)
from PyQt5.QtCore import pyqtSignal, Qt, QTimer, QMutex, QMutexLocker, QObject, QPropertyAnimation, QEasingCurve, QSize, QThread
from PyQt5.QtGui import QColor, QFont, QPainter, QPen, QBrush

from ..models.stats import SystemStats, AlertStats, TimeSeriesData, TimeSeriesPoint
from ..models.alert import Alert, Severity, AlertStatus
from ..models.log_event import LogEvent
from ..models.dashboard_status import DashboardStatusManager
from ..agent.app_logger import get_logger
from ..agent.operation_logger import OperationLogger, OperationType
from .window_state_manager import WindowStateManager
from .unified_state_manager import UnifiedStateManager
from .widgets.charts.time_series_chart import TimeSeriesChart
from .widgets.charts.pie_chart import PieChart as AdvancedPieChart
from .widgets.charts.bar_chart import BarChart

# 导入 AI 模型相关组件
try:
    from ..ai.model_manager import get_model_manager, AIModelManager, ConnectionTestResult
    from ..models.ai_model import AIModelConfig, ModelProvider
    from .model_switch_dialog import ModelSwitchDialog
    AI_MODEL_AVAILABLE = True
except ImportError:
    AI_MODEL_AVAILABLE = False
    # 类型存根（用于类型提示）
    AIModelManager = None  # type: ignore
    AIModelConfig = None  # type: ignore
    ModelProvider = None  # type: ignore
    ConnectionTestResult = None  # type: ignore


class StatusType(Enum):
    """状态类型枚举

    定义标准的状态类型和对应的颜色。
    """
    SUCCESS = ("#4CAF50", "成功")
    RUNNING = ("#4CAF50", "运行中")
    ACTIVE = ("#4CAF50", "活跃")
    WARNING = ("#FF9800", "警告")
    ERROR = ("#F44336", "错误")
    STOPPED = ("#666", "已停止")
    INACTIVE = ("#999", "未激活")
    DISCONNECTED = ("#FF9800", "未连接")
    CONNECTED = ("#4CAF50", "已连接")
    NORMAL = ("#4CAF50", "正常")
    LOADING = ("#2196F3", "加载中")

    def __init__(self, color: str, display: str):
        self.color = color
        self.display = display


class StatusCard(QFrame):
    """状态卡片

    显示单个状态指标的小卡片，支持状态类型和颜色过渡动画。
    """

    # 信号：卡片被点击
    clicked = pyqtSignal(str)

    # 状态颜色定义
    COLORS = {
        "success": "#4CAF50",
        "running": "#4CAF50",
        "active": "#4CAF50",
        "warning": "#FF9800",
        "error": "#F44336",
        "stopped": "#666",
        "inactive": "#999",
        "disconnected": "#FF9800",
        "connected": "#4CAF50",
        "normal": "#4CAF50",
        "loading": "#2196F3",
    }

    def __init__(self, title: str, value: str, color: str = "#2196F3",
                 enable_animation: bool = True, parent=None):
        """初始化状态卡片

        Args:
            title: 标题
            value: 显示值
            color: 主题颜色
            enable_animation: 是否启用颜色过渡动画
            parent: 父组件
        """
        super().__init__(parent)
        self._title = title
        self._value = value
        self._color = QColor(color)
        self._target_color = self._color
        self._enable_animation = enable_animation

        # 动画相关
        self._animation: Optional[QPropertyAnimation] = None
        self._animation_duration = 300  # 毫秒

        self._setup_ui()
        self._update_style()

    def _setup_ui(self):
        """设置UI"""
        self.setFrameStyle(QFrame.StyledPanel | QFrame.Raised)
        self.setLineWidth(1)
        self.setMinimumSize(150, 80)
        self.setCursor(Qt.PointingHandCursor)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 10, 15, 10)

        # 标题
        self._title_label = QLabel(self._title)
        self._title_label.setStyleSheet("color: #666; font-size: 12px;")
        layout.addWidget(self._title_label)

        # 值
        self._value_label = QLabel(self._value)
        layout.addWidget(self._value_label)

    def _update_style(self):
        """更新样式

        根据当前颜色值更新标签样式。
        """
        color_style = self._color.name()
        self._value_label.setStyleSheet(
            f"color: {color_style}; font-size: 24px; font-weight: bold;"
        )

    def mousePressEvent(self, event):
        """处理鼠标点击事件"""
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self._title)
        super().mousePressEvent(event)

    def _animate_color_change(self, from_color: QColor, to_color: QColor):
        """执行颜色过渡动画

        Args:
            from_color: 起始颜色
            to_color: 目标颜色
        """
        if not self._enable_animation:
            self._color = to_color
            self._update_style()
            return

        # 停止现有动画
        if self._animation:
            self._animation.stop()

        # 创建颜色过渡动画
        self._animation = QPropertyAnimation(self, b"geometry")
        self._animation.setDuration(self._animation_duration)
        self._animation.setEasingCurve(QEasingCurve.OutCubic)

        # 动画结束时设置最终颜色
        self._animation.finished.connect(
            lambda: self._on_animation_finished(to_color)
        )

        # 立即更新颜色并触发重绘
        self._color = to_color
        self._update_style()
        self.update()

    def _on_animation_finished(self, final_color: QColor):
        """动画结束回调

        Args:
            final_color: 最终颜色
        """
        self._color = final_color
        self._update_style()

    def update_value(self, value: str):
        """更新显示值

        Args:
            value: 新值
        """
        self._value = value
        self._value_label.setText(value)

    def set_status(self, value: str, color: str):
        """设置状态（值和颜色）

        Args:
            value: 状态值文本
            color: 颜色（十六进制字符串或 QColor）
        """
        old_color = self._color
        if isinstance(color, str):
            self._color = QColor(color)
        else:
            self._color = color

        self._value_label.setText(value)

        # 如果颜色变化，执行过渡
        if old_color != self._color:
            self._animate_color_change(old_color, self._color)
        else:
            self._update_style()

    def set_status_by_type(self, status_type: str, value: Optional[str] = None):
        """根据状态类型设置状态

        Args:
            status_type: 状态类型 (success/warning/error/stopped 等)
            value: 状态值文本，如果为 None 则使用默认值
        """
        color = self.COLORS.get(status_type.lower(), "#2196F3")

        if value is None:
            # 使用状态类型的默认显示值
            for st in StatusType:
                if st.name.lower() == status_type.lower():
                    value = st.display
                    break
            if value is None:
                value = status_type

        self.set_status(value, color)

    def get_color(self) -> QColor:
        """获取当前颜色

        Returns:
            当前颜色
        """
        return self._color

    def get_value(self) -> str:
        """获取当前显示值

        Returns:
            当前值
        """
        return self._value_label.text()


class AIConnectionTestThread(QThread):
    """AI 连接测试线程

    在后台测试模型连接，避免阻塞 UI。
    """

    # 信号定义
    test_started = pyqtSignal()  # 测试开始
    test_finished = pyqtSignal(bool, str)  # 测试完成 (成功, 消息)
    test_progress = pyqtSignal(str)  # 测试进度消息

    def __init__(self, model: AIModelConfig, parent=None):
        """初始化测试线程

        Args:
            model: 要测试的模型配置
            parent: 父对象
        """
        super().__init__(parent)
        self._model = model
        if AI_MODEL_AVAILABLE:
            self._manager = get_model_manager()
        else:
            self._manager = None
        self._is_running = True

    def run(self):
        """运行测试"""
        self.test_started.emit()

        if not AI_MODEL_AVAILABLE or self._manager is None:
            self.test_finished.emit(False, "AI 模块不可用")
            return

        try:
            self.test_progress.emit("正在测试连接...")

            result = self._manager.test_connection(
                model=self._model,
                timeout=min(self._model.timeout, 30)
            )

            if result.success:
                message = f"连接成功 (耗时 {result.duration_ms:.0f}ms)"
                self.test_finished.emit(True, message)
            else:
                self.test_finished.emit(False, f"连接失败: {result.message}")

        except Exception as e:
            self.test_finished.emit(False, f"测试异常: {e}")

    def stop(self):
        """停止测试"""
        self._is_running = False
        self.wait()


class AIStatusCard(QFrame):
    """AI 状态卡片

    增强的 AI 状态显示卡片，显示模型信息并提供快捷操作。
    """

    # 信号定义
    model_changed = pyqtSignal(str)  # model_id

    def __init__(self, title: str, parent=None):
        """初始化 AI 状态卡片

        Args:
            title: 卡片标题
            parent: 父组件
        """
        super().__init__(parent)

        self._current_model: Optional[AIModelConfig] = None
        self._is_connected = False
        self._test_thread: Optional[AIConnectionTestThread] = None

        # 获取模型管理器
        if AI_MODEL_AVAILABLE:
            self._manager = get_model_manager()
        else:
            self._manager = None

        self._setup_ui()
        self._load_current_model()

    def _setup_ui(self):
        """设置 UI"""
        self.setFrameStyle(QFrame.StyledPanel | QFrame.Raised)
        self.setLineWidth(1)
        self.setMinimumSize(280, 100)
        self.setMaximumSize(350, 120)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(6)

        # 顶部：标题和状态指示器
        header_layout = QHBoxLayout()

        self._title_label = QLabel("AI 模型")
        self._title_label.setStyleSheet("color: #666; font-size: 12px;")
        header_layout.addWidget(self._title_label)

        header_layout.addStretch()

        # 状态指示点
        self._status_dot = QLabel()
        self._status_dot.setFixedSize(12, 12)
        self._update_status_dot("#FF9800")  # 默认橙色（未连接）
        header_layout.addWidget(self._status_dot)

        layout.addLayout(header_layout)

        # 模型名称
        self._model_name_label = QLabel("未配置模型")
        self._model_name_label.setStyleSheet(
            "color: #333; font-size: 16px; font-weight: bold;"
        )
        layout.addWidget(self._model_name_label)

        # 提供商和状态
        self._provider_label = QLabel("点击下方按钮配置")
        self._provider_label.setStyleSheet("color: #666; font-size: 11px;")
        layout.addWidget(self._provider_label)

        # 快捷操作按钮
        button_layout = QHBoxLayout()
        button_layout.setSpacing(6)

        self._switch_button = QPushButton("切换模型")
        self._switch_button.setMinimumHeight(24)
        self._switch_button.setMaximumHeight(28)
        self._switch_button.setStyleSheet("""
            QPushButton {
                background-color: #2196F3;
                color: white;
                border: none;
                border-radius: 3px;
                padding: 2px 8px;
                font-size: 11px;
            }
            QPushButton:hover {
                background-color: #1976D2;
            }
            QPushButton:pressed {
                background-color: #0D47A1;
            }
            QPushButton:disabled {
                background-color: #BDBDBD;
            }
        """)
        self._switch_button.clicked.connect(self._on_switch_model)
        button_layout.addWidget(self._switch_button)

        self._test_button = QPushButton("测试连接")
        self._test_button.setMinimumHeight(24)
        self._test_button.setMaximumHeight(28)
        self._test_button.setStyleSheet("""
            QPushButton {
                background-color: #4CAF50;
                color: white;
                border: none;
                border-radius: 3px;
                padding: 2px 8px;
                font-size: 11px;
            }
            QPushButton:hover {
                background-color: #388E3C;
            }
            QPushButton:pressed {
                background-color: #1B5E20;
            }
            QPushButton:disabled {
                background-color: #BDBDBD;
            }
        """)
        self._test_button.clicked.connect(self._on_test_connection)
        button_layout.addWidget(self._test_button)

        layout.addLayout(button_layout)

        # 连接结果提示（临时显示）
        self._result_label = QLabel()
        self._result_label.setStyleSheet("color: #666; font-size: 10px;")
        self._result_label.setVisible(False)
        layout.addWidget(self._result_label)

        # 更新按钮可用状态
        self._update_button_state()

    def _update_status_dot(self, color: str):
        """更新状态指示点颜色

        Args:
            color: 颜色（十六进制）
        """
        self._status_dot.setStyleSheet(f"""
            QLabel {{
                background-color: {color};
                border-radius: 6px;
                border: 1px solid #ddd;
            }}
        """)

    def _load_current_model(self):
        """加载当前激活的模型"""
        if not AI_MODEL_AVAILABLE or self._manager is None:
            self._update_no_model()
            return

        try:
            active_model = self._manager.get_active_model()
            if active_model:
                self._current_model = active_model
                self._update_model_display(active_model)
                # 标记为连接状态（假设已配置即可用）
                self._is_connected = True
                self._update_status_dot("#4CAF50")
            else:
                self._update_no_model()
        except Exception as e:
            self._provider_label.setText(f"加载失败: {e}")
            self._update_status_dot("#F44336")

    def _update_no_model(self):
        """更新为无模型状态"""
        self._current_model = None
        self._is_connected = False
        self._model_name_label.setText("未配置模型")
        self._provider_label.setText("点击「切换模型」配置")
        self._update_status_dot("#FF9800")
        self._update_button_state()

    def _update_model_display(self, model: AIModelConfig):
        """更新模型显示信息

        Args:
            model: 模型配置
        """
        self._model_name_label.setText(model.name)

        provider_name = model.provider.display_name()
        self._provider_label.setText(f"{provider_name} | {model.model}")
        self._update_button_state()

    def _update_button_state(self):
        """更新按钮状态"""
        has_model = self._current_model is not None
        is_testing = self._test_thread is not None and self._test_thread.isRunning()

        self._switch_button.setEnabled(AI_MODEL_AVAILABLE and not is_testing)
        self._test_button.setEnabled(has_model and not is_testing)

        if is_testing:
            self._test_button.setText("测试中...")
        else:
            self._test_button.setText("测试连接")

    def _on_switch_model(self):
        """切换模型按钮点击"""
        if not AI_MODEL_AVAILABLE:
            self._show_result("AI 模块不可用", False)
            return

        try:
            dialog = ModelSwitchDialog(self)
            dialog.model_changed.connect(self._on_model_changed_from_dialog)
            dialog.exec_()
        except Exception as e:
            self._show_result(f"打开对话框失败: {e}", False)

    def _on_model_changed_from_dialog(self, model_id: str):
        """从对话框切换模型后的回调

        Args:
            model_id: 新的模型 ID
        """
        self._load_current_model()
        self.model_changed.emit(model_id)
        self._show_result(f"已切换到: {self._current_model.name if self._current_model else model_id}", True)

    def _on_test_connection(self):
        """测试连接按钮点击"""
        if not AI_MODEL_AVAILABLE or self._current_model is None:
            self._show_result("无可测试的模型", False)
            return

        # 停止现有测试
        if self._test_thread and self._test_thread.isRunning():
            self._test_thread.stop()
            self._test_thread = None

        # 启动新测试
        self._test_thread = AIConnectionTestThread(self._current_model, self)
        self._test_thread.test_started.connect(self._on_test_started)
        self._test_thread.test_finished.connect(self._on_test_finished)
        self._test_thread.test_progress.connect(self._on_test_progress)
        self._test_thread.start()

        self._update_button_state()

    def _on_test_started(self):
        """测试开始"""
        self._show_result("正在测试连接...", None)

    def _on_test_finished(self, success: bool, message: str):
        """测试完成

        Args:
            success: 是否成功
            message: 结果消息
        """
        self._show_result(message, success)
        self._update_button_state()

        # 更新连接状态指示
        if success:
            self._update_status_dot("#4CAF50")
            self._is_connected = True
        else:
            self._update_status_dot("#F44336")
            self._is_connected = False

        # 清理线程
        if self._test_thread:
            self._test_thread.deleteLater()
            self._test_thread = None

    def _on_test_progress(self, message: str):
        """测试进度更新

        Args:
            message: 进度消息
        """
        self._show_result(message, None)

    def _show_result(self, message: str, success: Optional[bool]):
        """显示结果消息

        Args:
            message: 消息内容
            success: 是否成功，None 表示进行中
        """
        self._result_label.setText(message)
        self._result_label.setVisible(True)

        if success is True:
            self._result_label.setStyleSheet("color: #4CAF50; font-size: 10px;")
        elif success is False:
            self._result_label.setStyleSheet("color: #F44336; font-size: 10px;")
        else:
            self._result_label.setStyleSheet("color: #2196F3; font-size: 10px;")

        # 3秒后隐藏
        if success is not None:
            QTimer.singleShot(3000, lambda: self._result_label.setVisible(False))

    def refresh(self):
        """刷新模型信息"""
        self._load_current_model()

    def is_connected(self) -> bool:
        """获取连接状态

        Returns:
            是否已连接
        """
        return self._is_connected

    def get_current_model_id(self) -> Optional[str]:
        """获取当前模型 ID

        Returns:
            模型 ID，无模型时返回 None
        """
        return self._current_model.model_id if self._current_model else None

    def cleanup(self):
        """清理资源

        停止可能正在运行的测试线程。
        在组件销毁前调用此方法。
        """
        if self._test_thread and self._test_thread.isRunning():
            self._test_thread.stop()
            self._test_thread.deleteLater()
            self._test_thread = None


class AlertTable(QTableWidget):
    """告警表格

    显示最近告警列表。
    """

    def __init__(self, parent=None):
        """初始化告警表格

        Args:
            parent: 父组件
        """
        super().__init__(parent)
        self._setup_ui()

    def _setup_ui(self):
        """设置UI"""
        self.setColumnCount(5)
        self.setHorizontalHeaderLabels(["时间", "级别", "来源", "标题", "消息"])

        # 设置列宽
        header = self.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.Stretch)
        header.setSectionResizeMode(4, QHeaderView.Stretch)

        self.setAlternatingRowColors(True)
        self.setSelectionBehavior(QTableWidget.SelectRows)
        self.setEditTriggers(QTableWidget.NoEditTriggers)

        # 最大显示行数
        self._max_rows = 50

    def add_alert(self, alert: Alert):
        """添加告警

        Args:
            alert: 告警对象
        """
        self.insertRow(0)
        row = 0  # 始终插入到第一行

        # 时间
        time_str = alert.created_at.strftime("%H:%M:%S") if alert.created_at else "-"
        self.setItem(row, 0, QTableWidgetItem(time_str))

        # 级别
        level_item = QTableWidgetItem(alert.severity.display_name)
        level_item.setForeground(self._severity_color(alert.severity))
        self.setItem(row, 1, level_item)

        # 来源 (使用rule_name)
        self.setItem(row, 2, QTableWidgetItem(alert.rule_name or "-"))

        # 标题
        self.setItem(row, 3, QTableWidgetItem(alert.title))

        # 描述
        self.setItem(row, 4, QTableWidgetItem(alert.description or ""))

        # 限制行数
        while self.rowCount() > self._max_rows:
            self.removeRow(self.rowCount() - 1)

    def _severity_color(self, severity: Severity) -> QColor:
        """获取严重级别颜色

        Args:
            severity: 严重级别

        Returns:
            颜色
        """
        colors = {
            Severity.INFO: QColor("#2196F3"),
            Severity.WARNING: QColor("#FF9800"),
            Severity.HIGH: QColor("#FF5722"),
            Severity.CRITICAL: QColor("#F44336"),
        }
        return colors.get(severity, QColor("#666"))

    def clear_alerts(self):
        """清除所有告警"""
        self.setRowCount(0)

    def load_alerts(self, alerts: List[Alert]) -> None:
        """批量加载告警

        用于从数据库加载历史告警到表格。

        Args:
            alerts: 告警列表
        """
        # 清除现有内容
        self.setRowCount(0)

        # 倒序加载（最新的在上面），但由于 insertRow(0) 会倒序，所以从后往前
        for alert in reversed(alerts):
            self.add_alert(alert)

        self._logger.debug(f"已加载 {len(alerts)} 条历史告警", "AlertTable")


class Dashboard(QWidget):
    """监控仪表盘

    实时显示系统状态、事件趋势、告警信息等。
    """

    # 信号定义
    refresh_requested = pyqtSignal()
    alert_clicked = pyqtSignal(object)

    def __init__(self, parent=None, operation_logger: Optional[OperationLogger] = None):
        """初始化仪表盘

        Args:
            parent: 父组件
            operation_logger: 操作日志记录器
        """
        super().__init__(parent)

        # 初始化日志
        self._logger = get_logger()
        self._operation_logger = operation_logger

        # 数据存储
        self._stats: Optional[SystemStats] = None
        self._alert_stats: Optional[AlertStats] = None
        self._recent_alerts: List[Alert] = []
        self._trend_data = TimeSeriesData("事件趋势", "条")

        # 线程安全
        self._mutex = QMutex()

        # 定时刷新
        self._refresh_timer = QTimer(self)
        self._refresh_timer.timeout.connect(self._on_refresh_timer)

        # 刷新间隔（默认5秒）
        self._refresh_interval_ms = 5000

        # 窗口状态管理器
        self._state_manager = WindowStateManager()

        # 仪表盘状态管理器
        self._status_manager = DashboardStatusManager()

        # 统一状态管理器（单例）
        self._unified_state = UnifiedStateManager()

        # 设置UI
        self._setup_ui()

        # 连接状态变更信号
        self._connect_state_signals()

        # 同步初始状态
        self._sync_initial_state()

        # 加载保存的配置
        self._load_widget_config()

        self._logger.debug(f"仪表盘已初始化 | size={self.width()}x{self.height()}", "Dashboard")

        # 诊断：检查图表组件初始尺寸
        QTimer.singleShot(100, self._diagnose_chart_sizes)

    def _setup_ui(self):
        """设置UI"""
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(10, 10, 10, 10)
        main_layout.setSpacing(10)

        # 状态卡片区域
        status_layout = QHBoxLayout()
        status_layout.setSpacing(10)

        self._agent_status_card = StatusCard("Agent状态", "已停止", "#666")
        self._collector_status_card = StatusCard("采集状态", "未启动", "#FF9800")

        # 使用增强的 AI 状态卡片
        if AI_MODEL_AVAILABLE:
            self._ai_status_card = AIStatusCard("AI 模型")
            # 连接模型变更信号
            self._ai_status_card.model_changed.connect(self._on_ai_model_changed)
        else:
            # AI 模块不可用时使用普通卡片
            self._ai_status_card = StatusCard("AI状态", "不可用", "#999")

        self._db_status_card = StatusCard("数据库", "正常", "#4CAF50")

        # 连接卡片点击信号
        self._agent_status_card.clicked.connect(self._on_card_clicked)
        self._collector_status_card.clicked.connect(self._on_card_clicked)
        self._db_status_card.clicked.connect(self._on_card_clicked)

        status_layout.addWidget(self._agent_status_card)
        status_layout.addWidget(self._collector_status_card)
        status_layout.addWidget(self._ai_status_card)
        status_layout.addWidget(self._db_status_card)
        status_layout.addStretch()

        main_layout.addLayout(status_layout)

        # 图表区域
        charts_layout = QHBoxLayout()
        charts_layout.setSpacing(10)

        # 左侧：趋势图表 (使用支持缩放平移的时间序列图表)
        left_layout = QVBoxLayout()
        left_layout.setSpacing(10)

        self._time_series_chart = TimeSeriesChart(self)
        # 使用更明显的颜色和参数
        self._time_series_chart.set_style(
            line_color="#1976D2",      # 深蓝色，更明显
            fill_color="#2196F3",      # 亮蓝色
            fill_alpha=0.4,            # 增加不透明度到40%
            grid_color="#E0E0E0",      # 浅灰色网格
            axis_color="#757575",      # 灰色坐标轴
            point_radius=6,            # 增大点到6像素
            line_width=3.0             # 增加线宽到3
        )
        # 设置最小高度确保图表有足够空间渲染
        self._time_series_chart.setMinimumHeight(250)
        left_layout.addWidget(self._time_series_chart, stretch=1)  # 添加拉伸因子

        # 柱状图：显示事件密度
        self._bar_chart = BarChart(self)
        self._bar_chart.setMinimumHeight(200)
        left_layout.addWidget(self._bar_chart, stretch=1)  # 添加拉伸因子

        charts_layout.addLayout(left_layout, 2)

        # 右侧：统计信息
        right_layout = QVBoxLayout()
        right_layout.setSpacing(10)

        # 统计卡片组
        stats_group = QGroupBox("统计信息")
        stats_layout = QGridLayout()
        stats_layout.setSpacing(10)

        self._total_events_label = self._create_stat_label("总事件数", "0")
        self._today_events_label = self._create_stat_label("今日事件", "0")
        self._total_alerts_label = self._create_stat_label("总告警数", "0")
        self._active_alerts_label = self._create_stat_label("活跃告警", "0")

        stats_layout.addWidget(self._total_events_label["widget"], 0, 0)
        stats_layout.addWidget(self._today_events_label["widget"], 0, 1)
        stats_layout.addWidget(self._total_alerts_label["widget"], 1, 0)
        stats_layout.addWidget(self._active_alerts_label["widget"], 1, 1)

        stats_group.setLayout(stats_layout)
        right_layout.addWidget(stats_group, stretch=0)  # 统计信息不拉伸

        # 热门事件
        top_events_group = QGroupBox("热门事件ID (Top 10)")
        top_events_layout = QVBoxLayout()
        self._top_events_table = QTableWidget()
        self._top_events_table.setColumnCount(2)
        self._top_events_table.setHorizontalHeaderLabels(["事件ID", "次数"])
        self._top_events_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self._top_events_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self._top_events_table.setMaximumHeight(200)
        self._top_events_table.setEditTriggers(QTableWidget.NoEditTriggers)
        top_events_layout.addWidget(self._top_events_table)
        top_events_group.setLayout(top_events_layout)
        right_layout.addWidget(top_events_group, stretch=0)  # 表格固定高度

        # EventID 分布饼图
        event_id_group = QGroupBox("事件ID分布")
        event_id_layout = QVBoxLayout()
        # 修复：父对象应该是 event_id_group 而非 top_events_group
        self._event_id_chart = AdvancedPieChart(event_id_group)
        self._event_id_chart.set_inner_radius_ratio(0.3)  # 减小空心比例，使饼图更明显
        self._event_id_chart.set_show_legend(True)
        self._event_id_chart.set_show_labels(False)  # 标签太多时隐藏
        # 使用更鲜艳的颜色方案
        self._event_id_chart.set_colors([
            "#E53935",  # 红色
            "#1E88E5",  # 蓝色
            "#43A047",  # 绿色
            "#FB8C00",  # 橙色
            "#8E24AA",  # 紫色
            "#00ACC1",  # 青色
            "#3949AB",  # 深蓝
            "#F4511E",  # 深橙
            "#616161",  # 深灰
            "#D81B60",  # 粉红
        ])
        # 连接点击筛选信号
        self._event_id_chart.slice_clicked.connect(self._on_event_id_slice_clicked)
        event_id_layout.addWidget(self._event_id_chart, stretch=1)  # 添加拉伸因子
        event_id_group.setLayout(event_id_layout)
        right_layout.addWidget(event_id_group, stretch=1)  # 饼图占据剩余空间

        charts_layout.addLayout(right_layout, 1)

        main_layout.addLayout(charts_layout)

        # 最近告警区域
        alerts_group = QGroupBox("最近告警")
        alerts_layout = QVBoxLayout()

        self._alert_table = AlertTable()
        alerts_layout.addWidget(self._alert_table)

        alerts_group.setLayout(alerts_layout)
        main_layout.addWidget(alerts_group)

    def _connect_state_signals(self) -> None:
        """连接统一状态管理器的状态变更信号

        将UnifiedStateManager的信号连接到Dashboard的状态更新方法，
        实现状态自动同步。
        """
        us = self._unified_state
        us.agent_status_changed.connect(self.set_agent_status)
        us.collector_status_changed.connect(self.set_collector_status)
        us.ai_status_changed.connect(self.set_ai_status)
        us.db_status_changed.connect(self.set_db_status)
        us.stats_changed.connect(self._on_stats_changed)
        self._logger.debug("状态变更信号已连接", "Dashboard")

    def _sync_initial_state(self) -> None:
        """同步初始状态

        从UnifiedStateManager获取当前状态并更新Dashboard显示。
        在初始化时调用一次，确保Dashboard与状态管理器同步。
        """
        us = self._unified_state
        self.set_agent_status(us.is_agent_running())
        self.set_collector_status(us.is_collector_running())
        self.set_ai_status(us.is_ai_connected())
        db_status, db_color = us.get_db_status()
        self.set_db_status(db_status, db_color)
        self._logger.debug("初始状态已同步", "Dashboard")

    def _on_stats_changed(self, stats: dict) -> None:
        """统计信息变更处理

        Args:
            stats: 统计信息字典
        """
        if stats:
            self._total_events_label["value"].setText(str(stats.get("total_events", 0)))
            self._today_events_label["value"].setText(str(stats.get("today_events", 0)))

    def showEvent(self, event) -> None:  # noqa: N802
        """仪表盘显示时的事件处理

        状态由UnifiedStateManager的信号自动驱动更新，
        无需手动从配置文件加载。
        """
        super().showEvent(event)
        # 状态由信号驱动，自动与UnifiedStateManager保持同步

    def _create_stat_label(self, title: str, value: str) -> dict:
        """创建统计标签

        Args:
            title: 标题
            value: 值

        Returns:
            包含widget和值标签的字典
        """
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(10, 5, 10, 5)

        title_label = QLabel(title)
        title_label.setStyleSheet("color: #666; font-size: 11px;")
        layout.addWidget(title_label)

        value_label = QLabel(value)
        value_label.setStyleSheet("color: #333; font-size: 20px; font-weight: bold;")
        layout.addWidget(value_label)

        return {"widget": widget, "title": title_label, "value": value_label}

    def start_refresh(self, interval_ms: int = 5000):
        """开始自动刷新

        Args:
            interval_ms: 刷新间隔（毫秒）
        """
        self._refresh_interval_ms = interval_ms
        self._refresh_timer.start(interval_ms)
        self._save_widget_config()
        self._logger.debug(f"仪表盘自动刷新已启动，间隔: {interval_ms}ms", "Dashboard")

    def stop_refresh(self):
        """停止自动刷新"""
        self._refresh_timer.stop()
        self._logger.debug("仪表盘自动刷新已停止", "Dashboard")

    def update_stats(self, stats: SystemStats, events: Optional[List[LogEvent]] = None):
        """更新统计信息

        Args:
            stats: 系统统计信息
            events: 可选的事件列表，用于更新时间序列图表
        """
        with QMutexLocker(self._mutex):
            self._stats = stats

        # 更新UI
        self._total_events_label["value"].setText(str(stats.total_events))
        self._today_events_label["value"].setText(str(stats.today_events))

        # 更新热门事件
        self._update_top_events(stats.top_event_ids)

        # 更新 EventID 分布饼图
        self._update_event_id_chart(stats.top_event_ids)

        # 更新时间序列图表 (如果提供了事件列表)
        if events:
            self._logger.debug(f"更新图表数据: {len(events)}条事件", "Dashboard")
            self._time_series_chart.set_data(events, "5min")
            self._bar_chart.set_data(events)
        # 【修复】移除 warning 日志，events 为空是正常情况（定时刷新时可能没有新数据）
        # else:
        #     self._logger.warning("events参数为空，图表将不更新", "Dashboard")

        # 强制刷新整个仪表盘
        self.repaint()

        self._logger.debug(f"统计信息已更新: {stats.total_events} 事件", "Dashboard")

    def _diagnose_chart_sizes(self) -> None:
        """诊断图表组件尺寸（用于调试）"""
        self._logger.debug(
            f"图表尺寸诊断 | "
            f"Dashboard={self.width()}x{self.height()}, "
            f"TimeSeriesChart={self._time_series_chart.width()}x{self._time_series_chart.height()}, "
            f"BarChart={self._bar_chart.width()}x{self._bar_chart.height()}, "
            f"PieChart={self._event_id_chart.width()}x{self._event_id_chart.height()}",
            "Dashboard"
        )

    def update_alert_stats(self, stats: AlertStats):
        """更新告警统计

        Args:
            stats: 告警统计信息
        """
        with QMutexLocker(self._mutex):
            self._alert_stats = stats

        self._total_alerts_label["value"].setText(str(stats.total_alerts))
        self._active_alerts_label["value"].setText(str(stats.active_alerts))

        self._logger.debug(f"告警统计已更新: {stats.total_alerts} 告警", "Dashboard")

    def add_alert(self, alert: Alert):
        """添加告警

        Args:
            alert: 告警对象
        """
        with QMutexLocker(self._mutex):
            self._recent_alerts.append(alert)
            if len(self._recent_alerts) > 50:
                self._recent_alerts = self._recent_alerts[-50:]

            # 更新统计信息
            if self._alert_stats is None:
                self._alert_stats = AlertStats()

            self._alert_stats.total_alerts += 1

            if alert.status == AlertStatus.ACTIVE:
                self._alert_stats.active_alerts += 1
            elif alert.status == AlertStatus.ACKNOWLEDGED:
                self._alert_stats.acknowledged_alerts += 1
            elif alert.status == AlertStatus.RESOLVED:
                self._alert_stats.resolved_alerts += 1

            # 按严重级别统计
            severity_name = alert.severity.name
            self._alert_stats.alert_by_severity[severity_name] = \
                self._alert_stats.alert_by_severity.get(severity_name, 0) + 1

            # 按规则统计
            self._alert_stats.alert_by_rule[alert.rule_name] = \
                self._alert_stats.alert_by_rule.get(alert.rule_name, 0) + 1

        # 更新表格
        self._alert_table.add_alert(alert)

        # 更新统计标签
        if self._alert_stats:
            self._total_alerts_label["value"].setText(str(self._alert_stats.total_alerts))
            self._active_alerts_label["value"].setText(str(self._alert_stats.active_alerts))

        self._logger.debug(f"告警已添加到仪表盘: {alert.title}", "Dashboard")

    def load_recent_alerts(self, alerts: List[Alert]) -> None:
        """加载历史告警

        从数据库加载的历史告警，添加到仪表盘显示。

        Args:
            alerts: 告警列表
        """
        if not alerts:
            self._logger.debug("无历史告警加载", "Dashboard")
            return

        with QMutexLocker(self._mutex):
            self._recent_alerts.extend(alerts)
            # 限制数量，保留最新的
            if len(self._recent_alerts) > 50:
                self._recent_alerts = self._recent_alerts[-50:]

        self._alert_table.load_alerts(alerts)
        self._logger.info(f"已加载 {len(alerts)} 条历史告警到仪表盘", "Dashboard")

    def set_agent_status(self, running: bool):
        """设置Agent状态

        Args:
            running: 是否运行中
        """
        status = "运行中" if running else "已停止"
        color = "#4CAF50" if running else "#666"
        self._agent_status_card.update_value(status)
        self._agent_status_card.set_status(status, color)

    def set_collector_status(self, running: bool):
        """设置采集状态

        Args:
            running: 是否运行中
        """
        status = "运行中" if running else "已停止"
        color = "#4CAF50" if running else "#666"
        self._collector_status_card.update_value(status)
        self._collector_status_card.set_status(status, color)

    def set_ai_status(self, connected: bool):
        """设置AI状态

        Args:
            connected: 是否已连接
        """
        # 如果使用的是增强的 AIStatusCard，则调用其 refresh 方法
        if AI_MODEL_AVAILABLE and isinstance(self._ai_status_card, AIStatusCard):
            self._ai_status_card.refresh()
        else:
            # 回退到普通卡片的行为
            status = "已连接" if connected else "未连接"
            color = "#4CAF50" if connected else "#FF9800"
            self._ai_status_card.update_value(status)
            self._ai_status_card.set_status(status, color)

    def _on_ai_model_changed(self, model_id: str):
        """AI 模型变更回调

        Args:
            model_id: 新的模型 ID
        """
        self._logger.info(f"AI 模型已切换: {model_id}", "Dashboard")

        # 记录操作日志
        if self._operation_logger:
            self._operation_logger.log_action(
                window_name="Dashboard",
                action=OperationType.CONFIG_CHANGE,
                details={
                    "action": "model_changed",
                    "model_id": model_id
                },
                ui_state=self._operation_logger.get_ui_snapshot(self)
            )

        # 通知统一状态管理器
        if AI_MODEL_AVAILABLE:
            self._unified_state.notify_ai_status_changed(True)

    def set_db_status(self, status: str, color: str = "#4CAF50"):
        """设置数据库状态

        Args:
            status: 状态文本
            color: 状态颜色
        """
        self._db_status_card.update_value(status)
        self._db_status_card.set_status(status, color)

    def _update_top_events(self, top_events: List[Tuple[int, int]]):
        """更新热门事件列表

        Args:
            top_events: (事件ID, 次数) 列表
        """
        self._top_events_table.setRowCount(0)
        for event_id, count in top_events[:10]:
            row = self._top_events_table.rowCount()
            self._top_events_table.insertRow(row)
            self._top_events_table.setItem(row, 0, QTableWidgetItem(str(event_id)))
            self._top_events_table.setItem(row, 1, QTableWidgetItem(str(count)))

    def _update_event_id_chart(self, top_events: List[Tuple[int, int]]) -> None:
        """更新 EventID 分布饼图

        Args:
            top_events: (事件ID, 次数) 列表
        """
        if not top_events:
            self._event_id_chart.set_data({})
            return

        # 转换为字典格式 {str(event_id): count}
        event_id_data = {str(event_id): count for event_id, count in top_events}
        self._event_id_chart.set_data(event_id_data, max_slices=10)

        self._logger.debug(
            f"EventID 饼图已更新: {len(top_events)} 个事件类型",
            "Dashboard"
        )

    def _on_event_id_slice_clicked(self, category: str, count: int) -> None:
        """EventID 饼图切片点击处理

        当用户点击饼图中的某个切片时，触发筛选事件。

        Args:
            category: 事件ID（字符串格式）
            count: 数量
        """
        self._logger.info(
            f"EventID 饼图切片点击: {category} ({count} 次)",
            "Dashboard"
        )

        # 发射筛选请求信号，用于过滤事件表格
        # 如果有事件表格组件，可以在这里连接筛选功能
        self.refresh_requested.emit()

        # 记录操作日志
        if self._operation_logger:
            try:
                self._operation_logger.log_action(
                    window_name="Dashboard",
                    action=OperationType.FILTER_CHANGE,
                    details={
                        "filter_type": "event_id",
                        "event_id": category,
                        "count": count
                    },
                    ui_state=self._operation_logger.get_ui_snapshot(self),
                    result="success"
                )
            except Exception as e:
                self._logger.warning(f"记录操作日志失败: {e}", "Dashboard")

    def _on_refresh_timer(self):
        """刷新定时器回调"""
        self.refresh_requested.emit()

    def _load_widget_config(self) -> None:
        """加载Widget配置"""
        try:
            state = self._state_manager.load_state("dashboard")
            if state and state.custom_state:
                # 恢复刷新间隔
                refresh_interval = state.custom_state.get("refresh_interval_ms", 5000)
                self._refresh_interval_ms = refresh_interval
                if self._refresh_timer.isActive():
                    self._refresh_timer.setInterval(refresh_interval)

                self._logger.debug(f"仪表盘配置已加载: 刷新间隔={refresh_interval}ms", "Dashboard")
        except Exception as e:
            self._logger.warning(f"加载仪表盘配置失败: {e}", "Dashboard")

    def _save_widget_config(self) -> None:
        """保存Widget配置"""
        try:
            state = self._state_manager.load_state("dashboard")
            if state is None:
                from ..models.window_state import WindowState
                state = WindowState(window_name="dashboard")

            # 保存自定义配置
            custom_state: Dict[str, Any] = {
                "refresh_interval_ms": self._refresh_interval_ms,
            }
            state.custom_state = custom_state

            self._state_manager.save_state("dashboard", state)
            self._logger.debug("仪表盘配置已保存", "Dashboard")
        except Exception as e:
            self._logger.warning(f"保存仪表盘配置失败: {e}", "Dashboard")

    def refresh(self):
        """手动刷新"""
        if self._operation_logger:
            self._operation_logger.log_action(
                window_name="Dashboard",
                action=OperationType.BUTTON_CLICK,
                details={"action": "手动刷新"},
                ui_state=self._operation_logger.get_ui_snapshot(self)
            )
        self.refresh_requested.emit()
        self._logger.debug("仪表盘已手动刷新", "Dashboard")

    def _on_card_clicked(self, card_title: str) -> None:
        """处理状态卡片点击

        Args:
            card_title: 被点击的卡片标题
        """
        if self._operation_logger:
            self._operation_logger.log_action(
                window_name="Dashboard",
                action=OperationType.BUTTON_CLICK,
                details={
                    "action": "card_click",
                    "card_title": card_title
                },
                ui_state=self._operation_logger.get_ui_snapshot(self)
            )
        self._logger.debug(f"状态卡片被点击: {card_title}", "Dashboard")

    def clear_data(self):
        """清除所有数据"""
        # 清除时间序列图表
        self._time_series_chart.set_data([], "5min")

        # 清除柱状图
        self._bar_chart.clear_data()

        # 清除告警表格
        self._alert_table.clear_alerts()

        # 清除热门事件表格
        self._top_events_table.setRowCount(0)

        # 清除 EventID 饼图
        self._event_id_chart.set_data({})

        # 重置统计标签
        self._total_events_label["value"].setText("0")
        self._today_events_label["value"].setText("0")
        self._total_alerts_label["value"].setText("0")
        self._active_alerts_label["value"].setText("0")

        with QMutexLocker(self._mutex):
            self._stats = None
            self._alert_stats = None
            self._recent_alerts = []
            self._trend_data = TimeSeriesData("事件趋势", "条")

        self._logger.debug("仪表盘数据已清除", "Dashboard")

    def cleanup(self):
        """清理资源

        停止定时器和可能正在运行的测试线程。
        在组件销毁前调用此方法。
        """
        # 停止刷新定时器
        self.stop_refresh()

        # 清理 AI 状态卡片的测试线程
        if AI_MODEL_AVAILABLE and isinstance(self._ai_status_card, AIStatusCard):
            self._ai_status_card.cleanup()

        self._logger.debug("仪表盘资源已清理", "Dashboard")
