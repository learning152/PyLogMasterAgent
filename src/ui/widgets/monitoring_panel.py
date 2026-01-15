# -*- coding: utf-8 -*-
"""监控面板 UI 组件

本模块实现实时监控面板，包括：
- 指标卡片显示
- 告警信息显示
- 实时更新

作者: PyLogMaster Agent
创建时间: 2026-01-05
"""

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
    QLabel, QScrollArea, QFrame, QPushButton, QSizePolicy
)
from PyQt5.QtCore import Qt, pyqtSignal, QTimer
from PyQt5.QtGui import QFont, QColor
from typing import Dict, List, Optional

from ...agent.app_logger import get_logger


class MetricCard(QFrame):
    """指标卡片 - 显示单个指标"""

    def __init__(self, name: str, unit: str = "", parent=None):
        super().__init__(parent)
        self._logger = get_logger()
        self.name = name
        self.unit = unit
        self.setup_ui()

    def setup_ui(self):
        """设置 UI"""
        self.setFrameStyle(QFrame.StyledPanel | QFrame.Raised)
        self.setAutoFillBackground(True)

        # 设置最小尺寸
        self.setMinimumSize(150, 100)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        layout = QVBoxLayout()
        layout.setSpacing(5)

        # 名称标签
        self.name_label = QLabel(self.name)
        self.name_label.setFont(QFont("Arial", 10))
        self.name_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.name_label)

        # 值标签
        self.value_label = QLabel("0")
        self.value_label.setFont(QFont("Arial", 20, QFont.Bold))
        self.value_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.value_label)

        # 单位标签
        self.unit_label = QLabel(self.unit)
        self.unit_label.setFont(QFont("Arial", 8))
        self.unit_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.unit_label)

        self.setLayout(layout)

        # 默认样式
        self.set_status("normal")

    def set_value(self, value: float, color: Optional[str] = None):
        """更新值

        Args:
            value: 指标值
            color: 可选的颜色值（如 "#ff0000"）
        """
        # 格式化显示
        if isinstance(value, float):
            text = f"{value:.1f}" if value < 1000 else f"{value:.0f}"
        else:
            text = str(value)

        self.value_label.setText(text)

        # 如果指定了颜色，设置值标签颜色
        if color:
            self.value_label.setStyleSheet(f"color: {color}; font-weight: bold;")
        else:
            self.value_label.setStyleSheet("")

    def set_status(self, status: str):
        """设置状态（normal/warning/error）

        Args:
            status: 状态名称
        """
        if status == "warning":
            self.setStyleSheet(
                "MetricCard { "
                "background-color: #fff3cd; "
                "border: 2px solid #ffc107; "
                "border-radius: 5px; "
                "}"
            )
        elif status == "error":
            self.setStyleSheet(
                "MetricCard { "
                "background-color: #f8d7da; "
                "border: 2px solid #dc3545; "
                "border-radius: 5px; "
                "}"
            )
        else:
            self.setStyleSheet(
                "MetricCard { "
                "background-color: #ffffff; "
                "border: 1px solid #dee2e6; "
                "border-radius: 5px; "
                "}"
            )


class AlertWidget(QFrame):
    """告警显示组件"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._logger = get_logger()
        self.alerts: List = []
        self.setup_ui()

    def setup_ui(self):
        """设置 UI"""
        self.setFrameStyle(QFrame.StyledPanel | QFrame.Raised)

        layout = QVBoxLayout()
        layout.setContentsMargins(5, 5, 5, 5)

        # 标题
        title = QLabel("告警信息")
        title.setFont(QFont("Arial", 12, QFont.Bold))
        layout.addWidget(title)

        # 告警列表
        self.alert_area = QScrollArea()
        self.alert_area.setWidgetResizable(True)
        self.alert_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        self.alert_container = QWidget()
        self.alert_layout = QVBoxLayout(self.alert_container)
        self.alert_layout.setContentsMargins(5, 5, 5, 5)
        self.alert_layout.setSpacing(5)
        self.alert_layout.addStretch()

        self.alert_area.setWidget(self.alert_container)
        layout.addWidget(self.alert_area, 1)  # stretch=1

        self.setLayout(layout)

    def add_alert(self, alert):
        """添加告警

        Args:
            alert: Alert 对象
        """
        # 获取告警消息
        message = getattr(alert, 'message', str(alert))
        severity = getattr(alert, 'severity', None)
        severity_value = severity.value if hasattr(severity, 'value') else 'info'

        alert_label = QLabel(message)
        alert_label.setWordWrap(True)
        alert_label.setTextFormat(Qt.PlainText)

        # 根据严重级别设置颜色
        severity_colors = {
            "info": "#d1ecf1",
            "warning": "#fff3cd",
            "error": "#f8d7da",
            "critical": "#f5c6cb"
        }
        bg_color = severity_colors.get(severity_value, "#ffffff")

        alert_label.setStyleSheet(f"""
            QLabel {{
                background-color: {bg_color};
                padding: 8px;
                border-radius: 4px;
                border: 1px solid #ddd;
            }}
        """)

        # 插入到 stretch 之前
        self.alert_layout.insertWidget(
            self.alert_layout.count() - 1, alert_label
        )
        self.alerts.append(alert)

        # 自动滚动到顶部
        QTimer.singleShot(0, lambda: self.alert_area.ensureVisible(0, 0))

        # 限制显示数量（最多显示 50 条）
        while len(self.alerts) > 50:
            # 从列表中移除
            self.alerts.pop(0)
            # 从布局中移除（保留最后的 stretch）
            if self.alert_layout.count() > 1:
                item = self.alert_layout.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()

    def clear_alerts(self):
        """清除告警"""
        # 移除所有告警标签（保留 stretch）
        while self.alert_layout.count() > 1:
            item = self.alert_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.alerts.clear()


class MonitoringPanel(QWidget):
    """监控面板 - 主组件

    负责显示实时监控指标和告警信息。

    信号:
        configure_requested: 配置请求信号
    """

    # 信号
    configure_requested = pyqtSignal()

    def __init__(self, metrics_collector=None, alert_engine=None, parent=None):
        super().__init__(parent)
        self._logger = get_logger()
        self._metrics_collector = metrics_collector
        self._alert_engine = alert_engine
        self._metric_cards: Dict[str, MetricCard] = {}
        self.setup_ui()
        self.setup_connections()

    def setup_ui(self):
        """设置 UI"""
        layout = QVBoxLayout()
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        # 标题栏
        header = QHBoxLayout()
        title = QLabel("实时监控")
        title.setFont(QFont("Arial", 14, QFont.Bold))
        header.addWidget(title)
        header.addStretch()

        # 配置按钮（可选功能）
        config_btn = QPushButton("配置")
        config_btn.setMaximumWidth(80)
        config_btn.clicked.connect(self.configure_requested.emit)
        header.addWidget(config_btn)

        layout.addLayout(header)

        # 指标网格
        self.metrics_grid = QGridLayout()
        self.metrics_grid.setSpacing(10)
        self.setup_metric_cards()
        layout.addLayout(self.metrics_grid)

        # 告警区域
        self.alert_widget = AlertWidget()
        self.alert_widget.setMinimumHeight(200)
        layout.addWidget(self.alert_widget, 1)  # stretch=1

        self.setLayout(layout)

    def setup_metric_cards(self):
        """设置指标卡片"""
        # 定义要显示的指标
        metrics_config = [
            ("events_collected", "已采集事件", "count"),
            ("events_analyzed", "已分析事件", "count"),
            ("collection_rate", "采集速率", "events/s"),
            ("analysis_rate", "分析速率", "events/s"),
            ("avg_analysis_time", "平均分析时间", "ms"),
            ("cpu_usage", "CPU 使用率", "%"),
            ("memory_usage", "内存使用", "MB"),
            ("error_count", "错误计数", "count"),
        ]

        row, col = 0, 0
        for metric_key, display_name, unit in metrics_config:
            card = MetricCard(display_name, unit)
            self._metric_cards[metric_key] = card
            self.metrics_grid.addWidget(card, row, col)

            col += 1
            if col >= 4:  # 每行4个
                col = 0
                row += 1

    def setup_connections(self):
        """设置信号连接"""
        if self._metrics_collector:
            try:
                self._metrics_collector.metrics_updated.connect(self.on_metrics_updated)
                self._metrics_collector.metric_changed.connect(self.on_metric_changed)
            except Exception as e:
                self._logger.error(
                    f"连接指标收集器信号失败: {e}",
                    "MonitoringPanel",
                    exc=e
                )

        if self._alert_engine:
            try:
                self._alert_engine.alert_triggered.connect(self.on_alert_triggered)
            except Exception as e:
                self._logger.error(
                    f"连接告警引擎信号失败: {e}",
                    "MonitoringPanel",
                    exc=e
                )

    def on_metrics_updated(self, metrics):
        """指标更新处理

        Args:
            metrics: SystemMetrics 对象
        """
        # 更新所有指标卡片
        for name, card in self._metric_cards.items():
            if hasattr(metrics, name):
                value = getattr(metrics, name)

                # 根据值设置状态
                status = "normal"
                color = None

                # 特殊处理某些指标
                if name == "cpu_usage":
                    if value > 90:
                        status = "error"
                        color = "#dc3545"
                    elif value > 70:
                        status = "warning"
                        color = "#ffc107"
                elif name == "memory_usage":
                    if value > 1024:  # 1GB
                        status = "warning"
                        color = "#ffc107"
                elif name == "error_count" and value > 0:
                    status = "error"
                    color = "#dc3545"
                elif name == "collection_rate" and value > 100:
                    # 高速率用绿色
                    color = "#28a745"
                elif name == "analysis_rate" and value > 100:
                    color = "#28a745"

                card.set_value(value, color)
                card.set_status(status)

    def on_metric_changed(self, name: str, value: float, unit: str):
        """单个指标变化处理

        Args:
            name: 指标名称
            value: 指标值
            unit: 指标单位
        """
        if name in self._metric_cards:
            self._metric_cards[name].set_value(value)

    def on_alert_triggered(self, alert):
        """告警触发处理

        Args:
            alert: Alert 对象
        """
        self.alert_widget.add_alert(alert)

    def set_metrics_collector(self, collector):
        """设置指标收集器

        Args:
            collector: MetricsCollector 实例
        """
        # 断开旧连接
        if self._metrics_collector:
            try:
                self._metrics_collector.metrics_updated.disconnect(self.on_metrics_updated)
                self._metrics_collector.metric_changed.disconnect(self.on_metric_changed)
            except Exception:
                pass

        # 设置新收集器
        self._metrics_collector = collector

        # 建立新连接
        if self._metrics_collector:
            self._metrics_collector.metrics_updated.connect(self.on_metrics_updated)
            self._metrics_collector.metric_changed.connect(self.on_metric_changed)

    def set_alert_engine(self, engine):
        """设置告警引擎

        Args:
            engine: AlertEngine 实例
        """
        # 断开旧连接
        if self._alert_engine:
            try:
                self._alert_engine.alert_triggered.disconnect(self.on_alert_triggered)
            except Exception:
                pass

        # 设置新引擎
        self._alert_engine = engine

        # 建立新连接
        if self._alert_engine:
            self._alert_engine.alert_triggered.connect(self.on_alert_triggered)

    def clear_alerts(self):
        """清除所有告警显示"""
        self.alert_widget.clear_alerts()

    def update_display(self):
        """手动更新显示（用于初始显示）"""
        if self._metrics_collector:
            metrics = self._metrics_collector.get_metrics()
            self.on_metrics_updated(metrics)
