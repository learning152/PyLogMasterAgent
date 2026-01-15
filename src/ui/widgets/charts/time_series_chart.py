# -*- coding: utf-8 -*-
"""时间序列图表组件

使用 PyQt5 QPainter 实现的时间序列图表，显示事件数量随时间变化。
支持鼠标拖拽平移、滚轮缩放、悬停提示等交互功能。
"""

from PyQt5.QtWidgets import QWidget, QVBoxLayout, QToolTip
from PyQt5.QtCore import Qt, QTimer, pyqtSignal, QPointF, QRectF, QPoint
from PyQt5.QtGui import QPainter, QColor, QPen, QFont, QBrush, QPainterPath
from typing import List, Dict, Optional, Tuple
from datetime import datetime, timedelta
from collections import OrderedDict
import math

from src.models.log_event import LogEvent
from src.agent.app_logger import get_logger


class TimeSeriesChart(QWidget):
    """时间序列图表组件

    显示事件数量随时间变化的折线图，支持：
    - 多种时间桶聚合（1min, 5min, 15min, 1hour, 1day）
    - 鼠标拖拽平移
    - 鼠标滚轮缩放
    - 悬停显示详细信息
    - 点击数据点发送信号
    """

    # 信号定义
    data_range_changed = pyqtSignal(datetime, datetime)
    point_clicked = pyqtSignal(datetime, int)

    # 时间桶配置
    TIME_BUCKETS = {
        "1min": timedelta(minutes=1),
        "5min": timedelta(minutes=5),
        "15min": timedelta(minutes=15),
        "1hour": timedelta(hours=1),
        "1day": timedelta(days=1),
    }

    # 默认样式配置
    DEFAULT_STYLE = {
        "line_color": "#3498db",
        "fill_color": "#3498db",
        "fill_alpha": 0.3,
        "grid_color": "#ecf0f1",
        "axis_color": "#7f8c8d",
        "point_radius": 3,
        "line_width": 2,
        "grid_width": 1,
        "axis_width": 2,
    }

    def __init__(self, parent=None):
        """初始化时间序列图表

        Args:
            parent: 父组件
        """
        super().__init__(parent)

        # 数据存储
        self._events: List[LogEvent] = []
        self._aggregated_data: Dict[datetime, int] = {}
        self._time_bucket = timedelta(minutes=5)

        # 视图范围
        self._view_start: Optional[datetime] = None
        self._view_end: Optional[datetime] = None

        # 样式配置
        self._style = self.DEFAULT_STYLE.copy()

        # 交互状态
        self._is_dragging = False
        self._drag_start_pos: Optional[QPointF] = None
        self._drag_start_time: Optional[datetime] = None
        self._hover_point: Optional[Tuple[QPointF, datetime, int]] = None

        # 边距
        self._margin_left = 60
        self._margin_right = 20
        self._margin_top = 20
        self._margin_bottom = 40

        # 启用鼠标追踪
        self.setMouseTracking(True)

        # 设置最小大小
        self.setMinimumSize(400, 300)

        # 设置背景色
        self.setAutoFillBackground(True)
        from PyQt5.QtGui import QPalette
        palette = self.palette()
        palette.setColor(QPalette.Window, QColor("#FFFFFF"))  # 白色背景
        self.setPalette(palette)

        # 日志记录器
        self._logger = get_logger()
        self._logger.info("TimeSeriesChart初始化完成", "TimeSeriesChart")

    def set_data(self, events: List[LogEvent], time_bucket: str = "5min") -> None:
        """设置数据并聚合

        Args:
            events: 日志事件列表
            time_bucket: 时间桶大小 (1min, 5min, 15min, 1hour, 1day)
        """
        self._events = events

        # 解析时间桶
        if time_bucket in self.TIME_BUCKETS:
            self._time_bucket = self.TIME_BUCKETS[time_bucket]
        else:
            self._logger.warning(f"未知的时间桶: {time_bucket}, 使用默认值5min", "TimeSeriesChart")
            self._time_bucket = timedelta(minutes=5)

        # 聚合数据
        self._aggregated_data = self.aggregate_by_time(events, self._time_bucket)

        # 设置初始视图范围
        if self._aggregated_data:
            self._view_start = min(self._aggregated_data.keys())
            self._view_end = max(self._aggregated_data.keys()) + self._time_bucket
        else:
            now = datetime.now()
            self._view_start = now - timedelta(hours=1)
            self._view_end = now

        self._logger.info(
            f"设置数据: {len(events)}条事件, 聚合为{len(self._aggregated_data)}个时间点",
            "TimeSeriesChart"
        )

        # 强制立即重绘（使用 repaint 而不是 update）
        self.repaint()

    def aggregate_by_time(
        self,
        events: List[LogEvent],
        bucket: timedelta
    ) -> Dict[datetime, int]:
        """按时间桶聚合事件数量

        Args:
            events: 日志事件列表
            bucket: 时间桶大小

        Returns:
            聚合后的数据字典 {时间桶开始时间: 事件数量}
        """
        if not events:
            return {}

        aggregated = OrderedDict()

        for event in events:
            # 计算时间桶开始时间（向下取整到桶边界）
            timestamp = event.timestamp
            bucket_start = self._floor_to_bucket(timestamp, bucket)

            # 累加计数
            if bucket_start in aggregated:
                aggregated[bucket_start] += 1
            else:
                aggregated[bucket_start] = 1

        # 填充空桶（可选，确保时间连续）
        if aggregated:
            start_time = min(aggregated.keys())
            end_time = max(aggregated.keys())

            current = start_time
            while current <= end_time:
                if current not in aggregated:
                    aggregated[current] = 0
                current += bucket

            # 重新排序
            aggregated = OrderedDict(sorted(aggregated.items()))

        return aggregated

    def _floor_to_bucket(self, timestamp: datetime, bucket: timedelta) -> datetime:
        """将时间戳向下取整到时间桶边界

        Args:
            timestamp: 原始时间戳
            bucket: 时间桶大小

        Returns:
            时间桶开始时间
        """
        # 计算从一天开始经过的秒数
        seconds_since_midnight = (
            timestamp.hour * 3600 +
            timestamp.minute * 60 +
            timestamp.second
        )

        # 计算桶的秒数
        bucket_seconds = int(bucket.total_seconds())

        # 向下取整到最近的桶
        floored_seconds = (seconds_since_midnight // bucket_seconds) * bucket_seconds

        # 构造新的时间戳
        floored = timestamp.replace(
            hour=floored_seconds // 3600,
            minute=(floored_seconds % 3600) // 60,
            second=floored_seconds % 60,
            microsecond=0
        )

        return floored

    def set_time_range(self, start: datetime, end: datetime) -> None:
        """设置显示的时间范围

        Args:
            start: 开始时间
            end: 结束时间
        """
        if start >= end:
            self._logger.warning(
                f"无效的时间范围: start={start}, end={end}",
                "TimeSeriesChart"
            )
            return

        self._view_start = start
        self._view_end = end

        self.data_range_changed.emit(start, end)
        self.update()

        self._logger.debug(
            f"设置时间范围: {start} -> {end}",
            "TimeSeriesChart"
        )

    def get_visible_range(self) -> Tuple[datetime, datetime]:
        """获取当前可见的时间范围

        Returns:
            (开始时间, 结束时间)
        """
        return (self._view_start, self._view_end)

    def set_style(self, **kwargs) -> None:
        """设置样式

        Args:
            **kwargs: 样式参数
        """
        self._style.update(kwargs)
        self.update()

    def paintEvent(self, event):
        """绘制图表

        Args:
            event: 绘制事件
        """
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        # 绘制背景
        self._draw_background(painter)

        # 如果没有数据，显示提示
        if not self._aggregated_data:
            self._draw_no_data(painter)
            painter.end()
            return

        # 计算绘图区域
        chart_rect = self._get_chart_rect()

        # 绘制网格
        self._draw_grid(painter, chart_rect)

        # 绘制坐标轴
        self._draw_axes(painter, chart_rect)

        # 绘制数据
        self._draw_data(painter, chart_rect)

        # 确保绘制完成
        painter.end()

    def _draw_background(self, painter: QPainter) -> None:
        """绘制背景

        Args:
            painter: 绘制器
        """
        painter.fillRect(self.rect(), QColor("#FFFFFF"))  # 白色背景

    def _draw_no_data(self, painter: QPainter) -> None:
        """绘制无数据提示

        Args:
            painter: 绘制器
        """
        painter.setPen(QColor("#95a5a6"))
        painter.setFont(QFont("Arial", 14))
        text = "暂无数据"
        rect = self.rect()
        painter.drawText(rect, Qt.AlignCenter, text)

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

    def _draw_grid(self, painter: QPainter, chart_rect: QRectF) -> None:
        """绘制网格

        Args:
            painter: 绘制器
            chart_rect: 图表区域
        """
        # 网格样式
        grid_color = QColor(self._style["grid_color"])
        grid_pen = QPen(grid_color, self._style["grid_width"])
        painter.setPen(grid_pen)

        # 绘制水平网格线
        max_count = max(self._aggregated_data.values()) if self._aggregated_data else 1
        grid_lines = 5
        for i in range(grid_lines + 1):
            y = chart_rect.bottom() - (chart_rect.height() * i / grid_lines)
            painter.drawLine(
                QPointF(chart_rect.left(), y),
                QPointF(chart_rect.right(), y)
            )

        # 绘制垂直网格线
        grid_lines_v = 6
        time_range = (self._view_end - self._view_start).total_seconds()
        for i in range(grid_lines_v + 1):
            x = chart_rect.left() + (chart_rect.width() * i / grid_lines_v)
            painter.drawLine(
                QPointF(x, chart_rect.top()),
                QPointF(x, chart_rect.bottom())
            )

    def _draw_axes(self, painter: QPainter, chart_rect: QRectF) -> None:
        """绘制坐标轴

        Args:
            painter: 绘制器
            chart_rect: 图表区域
        """
        axis_color = QColor(self._style["axis_color"])
        axis_pen = QPen(axis_color, self._style["axis_width"])
        painter.setPen(axis_pen)

        # 绘制X轴和Y轴
        painter.drawLine(
            QPointF(chart_rect.left(), chart_rect.bottom()),
            QPointF(chart_rect.right(), chart_rect.bottom())
        )
        painter.drawLine(
            QPointF(chart_rect.left(), chart_rect.top()),
            QPointF(chart_rect.left(), chart_rect.bottom())
        )

        # 绘制Y轴刻度和标签
        max_count = max(self._aggregated_data.values()) if self._aggregated_data else 1
        grid_lines = 5
        painter.setFont(QFont("Arial", 9))
        painter.setPen(axis_color)

        for i in range(grid_lines + 1):
            value = int(max_count * i / grid_lines)
            y = chart_rect.bottom() - (chart_rect.height() * i / grid_lines)

            # 刻度线
            painter.drawLine(
                QPointF(chart_rect.left() - 5, y),
                QPointF(chart_rect.left(), y)
            )

            # 标签
            label = str(value)
            painter.drawText(
                QRectF(0, y - 10, self._margin_left - 10, 20),
                Qt.AlignRight | Qt.AlignVCenter,
                label
            )

        # 绘制X轴刻度和标签
        grid_lines_v = 6
        for i in range(grid_lines_v + 1):
            time_offset = timedelta(
                seconds=(self._view_end - self._view_start).total_seconds() * i / grid_lines_v
            )
            time = self._view_start + time_offset
            x = chart_rect.left() + (chart_rect.width() * i / grid_lines_v)

            # 刻度线
            painter.drawLine(
                QPointF(x, chart_rect.bottom()),
                QPointF(x, chart_rect.bottom() + 5)
            )

            # 标签（格式化时间）
            label = self._format_time_label(time, time_offset)
            painter.drawText(
                QRectF(x - 30, chart_rect.bottom() + 8, 60, 20),
                Qt.AlignHCenter | Qt.AlignTop,
                label
            )

    def _format_time_label(self, time: datetime, offset: timedelta) -> str:
        """格式化时间标签

        Args:
            time: 时间
            offset: 时间偏移

        Returns:
            格式化的时间字符串
        """
        total_seconds = (self._view_end - self._view_start).total_seconds()

        # 根据时间范围选择格式
        if total_seconds <= 3600:  # 1小时内
            return time.strftime("%H:%M")
        elif total_seconds <= 86400:  # 1天内
            return time.strftime("%H:%M")
        elif total_seconds <= 604800:  # 1周内
            return time.strftime("%m-%d %H:%M")
        else:
            return time.strftime("%Y-%m-%d")

    def _draw_data(self, painter: QPainter, chart_rect: QRectF) -> None:
        """绘制数据

        Args:
            painter: 绘制器
            chart_rect: 图表区域
        """
        if not self._aggregated_data:
            return

        # 过滤可见范围内的数据
        visible_data = {
            t: c for t, c in self._aggregated_data.items()
            if self._view_start <= t <= self._view_end
        }

        if not visible_data:
            return

        max_count = max(self._aggregated_data.values()) if self._aggregated_data else 1
        time_range = (self._view_end - self._view_start).total_seconds()

        # 计算数据点坐标
        points = []
        for time, count in visible_data.items():
            x = chart_rect.left() + chart_rect.width() * (
                (time - self._view_start).total_seconds() / time_range
            )
            y = chart_rect.bottom() - chart_rect.height() * (count / max_count)
            points.append((QPointF(x, y), time, count))

        # 绘制填充区域
        if len(points) > 1:
            fill_color = QColor(self._style["fill_color"])
            fill_color.setAlphaF(self._style["fill_alpha"])

            path = QPainterPath()
            path_start = points[0][0]
            path.moveTo(path_start.x(), chart_rect.bottom())
            path.lineTo(path_start)

            for point, _, _ in points[1:]:
                path.lineTo(point)

            path.lineTo(points[-1][0].x(), chart_rect.bottom())
            path.closeSubpath()

            painter.setBrush(QBrush(fill_color))
            painter.setPen(Qt.NoPen)
            painter.drawPath(path)

        # 绘制折线
        line_color = QColor(self._style["line_color"])
        line_pen = QPen(line_color, self._style["line_width"])
        painter.setPen(line_pen)
        painter.setBrush(Qt.NoBrush)

        if len(points) > 1:
            path = QPainterPath()
            path.moveTo(points[0][0])
            for point, _, _ in points[1:]:
                path.lineTo(point)
            painter.drawPath(path)

        # 绘制数据点
        point_radius = self._style.get("point_radius", 4)
        for point, time, count in points:
            # 检查是否是悬停点
            if self._hover_point and self._hover_point[1] == time:
                # 高亮悬停点
                painter.setBrush(QBrush(QColor("#e74c3c")))
                painter.setPen(QPen(QColor("#c0392b"), 2))
                painter.drawEllipse(point, point_radius + 2, point_radius + 2)
            elif len(points) <= 50:  # 数据点较少时显示所有点
                painter.setBrush(QBrush(line_color))
                painter.setPen(QPen(QColor("#ffffff"), 1))
                painter.drawEllipse(point, point_radius, point_radius)

    def mousePressEvent(self, event):
        """鼠标按下事件

        Args:
            event: 鼠标事件
        """
        if event.button() == Qt.LeftButton:
            self._is_dragging = True
            self._drag_start_pos = event.pos()
            self._drag_start_time = self._view_start
            self.setCursor(Qt.ClosedHandCursor)

            # 检查是否点击了数据点
            self._check_point_click(event.pos())

    def mouseMoveEvent(self, event):
        """鼠标移动事件

        Args:
            event: 鼠标事件
        """
        # 如果视图范围未初始化，跳过处理
        if self._view_start is None or self._view_end is None:
            return

        if self._is_dragging:
            # 拖拽平移
            delta = event.pos() - self._drag_start_pos
            chart_rect = self._get_chart_rect()

            # 计算时间偏移
            time_range = self._view_end - self._view_start
            time_delta = timedelta(
                seconds=time_range.total_seconds() * delta.x() / chart_rect.width()
            )

            # 更新视图范围
            self._view_start = self._drag_start_time - time_delta
            self._view_end = self._view_start + time_range

            self.update()
        else:
            # 悬停检测
            self._check_hover(event.pos())

    def mouseReleaseEvent(self, event):
        """鼠标释放事件

        Args:
            event: 鼠标事件
        """
        if event.button() == Qt.LeftButton:
            self._is_dragging = False
            self.setCursor(Qt.ArrowCursor)

            # 发送范围变化信号
            if self._view_start and self._view_end:
                self.data_range_changed.emit(self._view_start, self._view_end)

    def wheelEvent(self, event):
        """鼠标滚轮事件（缩放）

        Args:
            event: 滚轮事件
        """
        # 如果视图范围未初始化，跳过处理
        if self._view_start is None or self._view_end is None:
            return

        # 计算缩放中心点
        mouse_pos = event.pos()
        chart_rect = self._get_chart_rect()

        if not chart_rect.contains(mouse_pos):
            return

        # 计算鼠标位置对应的时间
        time_range = self._view_end - self._view_start
        x_ratio = (mouse_pos.x() - chart_rect.left()) / chart_rect.width()
        center_time = self._view_start + timedelta(
            seconds=time_range.total_seconds() * x_ratio
        )

        # 计算缩放因子
        angle = event.angleDelta().y()
        zoom_factor = 1.1 if angle > 0 else 0.9

        # 应用缩放
        new_time_range = timedelta(
            seconds=time_range.total_seconds() / zoom_factor
        )

        # 限制最小/最大缩放
        min_range = self._time_bucket * 10
        max_range = timedelta(days=30)

        if new_time_range < min_range:
            new_time_range = min_range
        elif new_time_range > max_range:
            new_time_range = max_range

        # 保持中心点不变
        self._view_start = center_time - timedelta(
            seconds=new_time_range.total_seconds() * x_ratio
        )
        self._view_end = self._view_start + new_time_range

        self.update()

    def _check_hover(self, pos: QPoint) -> None:
        """检查悬停点

        Args:
            pos: 鼠标位置
        """
        if not self._aggregated_data:
            return

        # 如果视图范围未初始化，跳过处理
        if self._view_start is None or self._view_end is None:
            return

        chart_rect = self._get_chart_rect()
        if not chart_rect.contains(pos):
            self._hover_point = None
            QToolTip.hideText()
            self.update()
            return

        # 查找最近的数据点
        max_count = max(self._aggregated_data.values())
        time_range = (self._view_end - self._view_start).total_seconds()

        min_distance = 20  # 像素
        nearest_point = None

        for time, count in self._aggregated_data.items():
            if time < self._view_start or time > self._view_end:
                continue

            x = chart_rect.left() + chart_rect.width() * (
                (time - self._view_start).total_seconds() / time_range
            )
            y = chart_rect.bottom() - chart_rect.height() * (count / max_count)
            point = QPointF(x, y)

            distance = math.sqrt((pos.x() - x) ** 2 + (pos.y() - y) ** 2)
            if distance < min_distance:
                min_distance = distance
                nearest_point = (point, time, count)

        if nearest_point:
            self._hover_point = nearest_point

            # 显示 tooltip
            point, time, count = nearest_point
            tooltip_text = f"时间: {time.strftime('%Y-%m-%d %H:%M')}\n数量: {count}"
            QToolTip.showText(self.mapToGlobal(pos), tooltip_text)
        else:
            self._hover_point = None
            QToolTip.hideText()

        self.update()

    def _check_point_click(self, pos: QPointF) -> None:
        """检查是否点击了数据点

        Args:
            pos: 鼠标位置
        """
        if self._hover_point:
            _, time, count = self._hover_point
            self.point_clicked.emit(time, count)

            self._logger.debug(
                f"点击数据点: {time.strftime('%Y-%m-%d %H:%M')}, 数量={count}",
                "TimeSeriesChart"
            )
