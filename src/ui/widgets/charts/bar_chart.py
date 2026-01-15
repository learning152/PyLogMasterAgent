# -*- coding: utf-8 -*-
"""柱状图组件 - 用于显示事件密度

使用 PyQt5 QPainter 实现的自定义柱状图组件，支持：
- 按时间分组显示事件密度
- 自动调整柱子宽度和间距
- 悬停显示 tooltip
- 点击柱子筛选时间范围
- 渐变填充效果
"""

from collections import defaultdict
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

from PyQt5.QtCore import Qt, pyqtSignal, QPointF, QRectF
from PyQt5.QtGui import (
    QPainter, QColor, QPen, QFont, QPainterPath,
    QBrush, QLinearGradient
)
from PyQt5.QtWidgets import QWidget, QToolTip

from ....agent.app_logger import get_logger

logger = get_logger(__name__)


class BarChart(QWidget):
    """柱状图组件 - 用于显示事件密度

    显示按时间分组的事件数量分布，支持点击筛选、悬停提示等功能。
    """

    # 信号定义
    bar_clicked = pyqtSignal(datetime, datetime, int)  # start, end, count
    bar_hovered = pyqtSignal(datetime, datetime, int)

    # 默认颜色方案
    DEFAULT_COLORS = {
        "bar_start": "#3498db",  # 柱子底部颜色（蓝）
        "bar_end": "#2980b9",    # 柱子顶部颜色（深蓝）
        "bar_hover": "#e74c3c",  # 悬停颜色（红）
        "grid": "#E0E0E0",       # 网格线颜色
        "axis": "#757575",       # 坐标轴颜色
        "text": "#666666",       # 文本颜色
        "background": "#FFFFFF", # 背景颜色
    }

    def __init__(self, parent=None):
        """初始化柱状图组件

        Args:
            parent: 父组件
        """
        super().__init__(parent)

        # 数据
        self._events: List = []
        self._bar_data: List[Dict] = []  # [{start, end, count, rect}]
        self._max_count = 0

        # 配置
        self._bar_width = 30
        self._bar_spacing = 10
        self._margin_left = 50
        self._margin_right = 20
        self._margin_top = 30
        self._margin_bottom = 40
        self._colors = self.DEFAULT_COLORS.copy()

        # 交互状态
        self._hovered_bar: Optional[Dict] = None

        # 启用鼠标跟踪
        self.setMouseTracking(True)

        # 设置背景色
        self.setAutoFillBackground(True)
        from PyQt5.QtGui import QPalette
        palette = self.palette()
        palette.setColor(QPalette.Window, QColor(self._colors["background"]))
        self.setPalette(palette)

        logger.info("柱状图组件初始化完成", "BarChart")

    def set_data(self, events: List, bar_width: int = 30) -> None:
        """设置事件数据

        Args:
            events: 事件列表
            bar_width: 柱子宽度（像素）
        """
        self._events = events
        self._bar_width = bar_width
        self._aggregate_data()
        self._update_geometry()
        self.repaint()

        logger.info(
            f"柱状图数据已设置: {len(events)}个事件, {len(self._bar_data)}个柱子",
            "BarChart"
        )

    def set_colors(self, colors: Dict[str, str]) -> None:
        """设置颜色方案

        Args:
            colors: 颜色字典
        """
        self._colors.update(colors)
        self.update()

    def _aggregate_data(self) -> None:
        """聚合事件数据到时间柱"""
        self._bar_data.clear()
        self._max_count = 0

        if not self._events:
            return

        # 按小时分组
        counts = defaultdict(int)
        for event in self._events:
            if hasattr(event, 'timestamp'):
                timestamp = event.timestamp
            elif isinstance(event, dict) and 'timestamp' in event:
                timestamp = datetime.fromisoformat(event['timestamp'])
            else:
                continue

            # 按小时聚合
            hour_key = timestamp.replace(minute=0, second=0, microsecond=0)
            counts[hour_key] += 1

        # 计算最大值
        self._max_count = max(counts.values()) if counts else 1

        # 转换为有序列表
        for time_key in sorted(counts.keys()):
            count = counts[time_key]
            self._bar_data.append({
                'start': time_key,
                'end': time_key + timedelta(hours=1),
                'count': count,
                'rect': None  # 稍后计算
            })

        logger.debug(
            f"数据聚合完成: max_count={self._max_count}, bars={len(self._bar_data)}",
            "BarChart"
        )

    def _update_geometry(self) -> None:
        """更新组件几何信息"""
        if not self._bar_data:
            return

        # 计算所需宽度
        total_width = (
            self._margin_left +
            len(self._bar_data) * (self._bar_width + self._bar_spacing) +
            self._margin_right
        )

        min_height = 200
        self.setMinimumSize(min(total_width, 2000), min_height)

    def _get_chart_rect(self) -> QRectF:
        """获取图表绘制区域

        Returns:
            图表区域矩形
        """
        return QRectF(
            self._margin_left,
            self._margin_top,
            self.width() - self._margin_left - self._margin_right,
            self.height() - self._margin_top - self._margin_bottom
        )

    def paintEvent(self, event):
        """绘制图表

        Args:
            event: 绘制事件
        """
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        # 绘制背景
        painter.fillRect(self.rect(), QColor(self._colors["background"]))

        if not self._bar_data:
            self._draw_no_data(painter)
            painter.end()
            return

        # 获取图表区域
        chart_rect = self._get_chart_rect()

        # 绘制网格和坐标轴
        self._draw_grid(painter, chart_rect)

        # 绘制柱子
        self._draw_bars(painter, chart_rect)

        # 绘制坐标轴标签
        self._draw_labels(painter, chart_rect)

        painter.end()

    def _draw_no_data(self, painter: QPainter) -> None:
        """绘制无数据提示

        Args:
            painter: 绘制器
        """
        painter.setPen(QColor("#999"))
        painter.setFont(QFont("Arial", 12))
        painter.drawText(
            self.rect(),
            Qt.AlignCenter,
            "暂无数据\n请先采集日志事件"
        )

    def _draw_grid(self, painter: QPainter, chart_rect: QRectF) -> None:
        """绘制网格线

        Args:
            painter: 绘制器
            chart_rect: 图表区域
        """
        painter.setPen(QPen(QColor(self._colors["grid"]), 1))
        painter.setBrush(Qt.NoBrush)

        # 绘制水平网格线（5条）
        grid_lines = 5
        for i in range(grid_lines + 1):
            y = chart_rect.top() + (chart_rect.height() * i / grid_lines)
            painter.drawLine(
                QPointF(chart_rect.left(), y),
                QPointF(chart_rect.right(), y)
            )

        # 绘制坐标轴
        painter.setPen(QPen(QColor(self._colors["axis"]), 2))
        # X轴
        painter.drawLine(
            QPointF(chart_rect.left(), chart_rect.bottom()),
            QPointF(chart_rect.right(), chart_rect.bottom())
        )
        # Y轴
        painter.drawLine(
            QPointF(chart_rect.left(), chart_rect.top()),
            QPointF(chart_rect.left(), chart_rect.bottom())
        )

    def _draw_bars(self, painter: QPainter, chart_rect: QRectF) -> None:
        """绘制柱子

        Args:
            painter: 绘制器
            chart_rect: 图表区域
        """
        # 计算实际柱子宽度（可能需要压缩以适应宽度）
        available_width = chart_rect.width()
        num_bars = len(self._bar_data)
        actual_spacing = self._bar_spacing
        actual_bar_width = self._bar_width

        # 如果总宽度超过可用宽度，压缩间距和柱宽
        total_needed = num_bars * (actual_bar_width + actual_spacing)
        if total_needed > available_width:
            scale = available_width / total_needed
            actual_bar_width = max(5, int(actual_bar_width * scale))
            actual_spacing = max(2, int(actual_spacing * scale))

        # 绘制每个柱子
        x = chart_rect.left()
        for bar in self._bar_data:
            # 计算柱子高度
            bar_height = (bar['count'] / self._max_count) * chart_rect.height()
            y = chart_rect.bottom() - bar_height

            # 创建柱子矩形
            bar_rect = QRectF(x, y, actual_bar_width, bar_height)
            bar['rect'] = bar_rect

            # 创建渐变填充
            gradient = QLinearGradient(bar_rect.topLeft(), bar_rect.bottomLeft())
            if self._hovered_bar == bar:
                gradient.setColorAt(0, QColor(self._colors["bar_hover"]))
                gradient.setColorAt(1, QColor("#c0392b"))
            else:
                gradient.setColorAt(0, QColor(self._colors["bar_start"]))
                gradient.setColorAt(1, QColor(self._colors["bar_end"]))

            painter.setBrush(QBrush(gradient))
            painter.setPen(QPen(QColor("#ffffff"), 1))
            painter.drawRect(bar_rect)

            # 绘制柱子顶部的数值
            if actual_bar_width >= 20:  # 只有柱子够宽时才显示数值
                painter.setPen(QColor(self._colors["text"]))
                painter.setFont(QFont("Arial", 8))
                text = str(bar['count'])
                text_rect = QRectF(
                    bar_rect.center().x() - 15,
                    bar_rect.top() - 15,
                    30,
                    12
                )
                painter.drawText(text_rect, Qt.AlignCenter, text)

            x += actual_bar_width + actual_spacing

    def _draw_labels(self, painter: QPainter, chart_rect: QRectF) -> None:
        """绘制坐标轴标签

        Args:
            painter: 绘制器
            chart_rect: 图表区域
        """
        painter.setPen(QColor(self._colors["text"]))
        painter.setFont(QFont("Arial", 9))

        # Y轴刻度
        grid_lines = 5
        for i in range(grid_lines + 1):
            value = int(self._max_count * (grid_lines - i) / grid_lines)
            y = chart_rect.top() + (chart_rect.height() * i / grid_lines)

            # 刻度线
            painter.drawLine(
                QPointF(chart_rect.left() - 5, y),
                QPointF(chart_rect.left(), y)
            )

            # 标签
            label = str(value)
            text_rect = QRectF(0, y - 8, self._margin_left - 10, 16)
            painter.drawText(text_rect, Qt.AlignRight | Qt.AlignVCenter, label)

        # X轴标签（时间）
        # 根据柱子数量决定显示多少标签
        num_labels = min(6, len(self._bar_data))
        if num_labels > 0:
            step = max(1, len(self._bar_data) // num_labels)
            for i in range(0, len(self._bar_data), step):
                bar = self._bar_data[i]
                if bar['rect']:
                    x = bar['rect'].center().x()
                    time_str = bar['start'].strftime("%H:%M")
                    text_rect = QRectF(x - 20, chart_rect.bottom() + 5, 40, 16)
                    painter.drawText(text_rect, Qt.AlignCenter, time_str)

    def mouseMoveEvent(self, event):
        """鼠标移动事件（悬停检测）

        Args:
            event: 鼠标事件
        """
        pos = event.pos()
        prev_hovered = self._hovered_bar

        # 检测是否悬停在柱子上
        self._hovered_bar = None
        for bar in self._bar_data:
            if bar['rect'] and bar['rect'].contains(pos):
                self._hovered_bar = bar

                # 显示 tooltip
                tooltip_text = (
                    f"时间: {bar['start'].strftime('%Y-%m-%d %H:00')}\n"
                    f"事件数: {bar['count']}"
                )
                QToolTip.showText(event.globalPos(), tooltip_text, self)

                # 发送信号
                self.bar_hovered.emit(bar['start'], bar['end'], bar['count'])
                break

        # 如果悬停状态改变，触发重绘
        if prev_hovered != self._hovered_bar:
            self.update()

    def mousePressEvent(self, event):
        """鼠标点击事件

        Args:
            event: 鼠标事件
        """
        if event.button() != Qt.LeftButton:
            return

        pos = event.pos()

        # 检测是否点击柱子
        for bar in self._bar_data:
            if bar['rect'] and bar['rect'].contains(pos):
                self.bar_clicked.emit(bar['start'], bar['end'], bar['count'])
                logger.info(
                    f"柱状图柱子点击: {bar['start'].strftime('%Y-%m-%d %H:00')} - {bar['count']}个事件",
                    "BarChart"
                )
                return

    def leaveEvent(self, event):
        """鼠标离开事件"""
        self._hovered_bar = None
        self.update()
        QToolTip.hideText()

    def clear_data(self) -> None:
        """清除所有数据"""
        self._events.clear()
        self._bar_data.clear()
        self._max_count = 0
        self._hovered_bar = None
        self.update()

        logger.info("柱状图数据已清除", "BarChart")

    def sizeHint(self):
        """推荐大小"""
        from PyQt5.QtCore import QSize
        return QSize(400, 200)

    def minimumSizeHint(self):
        """最小大小"""
        from PyQt5.QtCore import QSize
        return QSize(200, 150)
