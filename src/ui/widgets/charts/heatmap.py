# -*- coding: utf-8 -*-
"""热力图组件

显示事件密集度的热力图，支持不同时间分辨率和颜色方案。
"""

from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PyQt5.QtCore import Qt, pyqtSignal, QPoint, QRectF
from PyQt5.QtGui import (
    QPainter, QColor, QPen, QFont, QBrush, QMouseEvent,
    QHoverEvent, QPainterPath
)
from PyQt5.QtWidgets import QWidget, QVBoxLayout, QToolTip

from ....models.log_event import LogEvent
from ....agent.app_logger import get_logger

logger = get_logger(__name__)


class Heatmap(QWidget):
    """热力图组件 - 显示事件密集度

    支持三种时间分辨率：
    - hour: 按小时聚合（24小时 x 多天）
    - day: 按天聚合（7天 x 多周）
    - week: 按周聚合（周一到周日 x 多月）

    支持四种颜色方案：
    - gradient: 渐变蓝色
    - heatmap: 热力图蓝色
    - cool: 冷色调
    - warm: 暖色调
    """

    # 信号
    cell_clicked = pyqtSignal(datetime, datetime, int)  # start, end, count
    cell_hovered = pyqtSignal(datetime, datetime, int)

    # 颜色方案定义
    COLOR_SCHEMES = {
        "gradient": ["#ebf4fb", "#d6e9f8", "#b3d7f0", "#7eb6e6", "#3498db", "#2980b9"],
        "heatmap": ["#f7fbff", "#deebf7", "#c6dbef", "#9ecae1", "#6baed6", "#2171b5"],
        "cool": ["#f7fbff", "#deebf7", "#c6dbef", "#9ecae1", "#6baed6", "#08519c"],
        "warm": ["#fff5f0", "#fee0d2", "#fcbba1", "#fc9272", "#fb6a4a", "#cb181d"],
        # 高对比度配色方案 - 即使在浅色背景上也明显可见
        "contrast": ["#ffffcc", "#ffeda0", "#fed976", "#feb24c", "#fd8d3c", "#fc4e2a", "#e31a1c", "#bd0026"],
    }

    # 时间标签格式
    TIME_FORMATS = {
        "hour": "%H:00",
        "day": "%m/%d",
        "week": "%m/%d",
    }

    def __init__(self, parent=None):
        """初始化热力图

        Args:
            parent: 父组件
        """
        super().__init__(parent)

        # 数据
        self._events: List[LogEvent] = []
        self._heat_data: Dict[Tuple[datetime, datetime], int] = {}
        self._max_count = 0

        # 配置
        self._resolution = "hour"  # hour, day, week
        self._color_scheme = "gradient"
        self._cell_size = 20
        self._cell_padding = 2
        self._margin = 40
        self._legend_height = 30

        # 交互状态
        self._hovered_cell: Optional[Tuple[datetime, datetime, int]] = None
        self._cells: List[Dict] = []  # 存储单元格位置用于交互

        # 启用鼠标跟踪
        self.setMouseTracking(True)

        # 视觉调试：设置明显的背景色
        self.setAutoFillBackground(True)
        from PyQt5.QtGui import QPalette
        palette = self.palette()
        palette.setColor(QPalette.Window, QColor("#E0FFE0"))  # 浅绿色
        self.setPalette(palette)

        # 增大单元格尺寸以便更明显可见
        self._cell_size = 50  # 从 20 增加到 50
        self._margin = 60    # 增加边距

        logger.info("热力图组件初始化完成", "Heatmap")

    def set_data(self, events: List[LogEvent]) -> None:
        """设置事件数据

        Args:
            events: 事件列表
        """
        self._events = events
        self._aggregate_data()
        self._update_geometry()
        self.repaint()  # 强制立即重绘

        logger.info(
            f"热力图数据已设置 [resolution={self._resolution}]: "
            f"{len(events)}个事件, {len(self._heat_data)}个时间单元",
            "Heatmap"
        )

    def set_time_resolution(self, resolution: str) -> None:
        """设置时间分辨率

        Args:
            resolution: hour, day, week

        Raises:
            ValueError: 无效的分辨率
        """
        valid_resolutions = ["hour", "day", "week"]
        if resolution not in valid_resolutions:
            raise ValueError(f"无效的分辨率: {resolution}. 必须是 {valid_resolutions}")

        if self._resolution != resolution:
            self._resolution = resolution
            self._aggregate_data()
            self._update_geometry()
            self.update()

            logger.info(f"时间分辨率已更改: {resolution}", "Heatmap")

    def set_color_scheme(self, scheme: str) -> None:
        """设置颜色方案

        Args:
            scheme: gradient, heatmap, cool, warm

        Raises:
            ValueError: 无效的颜色方案
        """
        valid_schemes = list(self.COLOR_SCHEMES.keys())
        if scheme not in valid_schemes:
            raise ValueError(f"无效的颜色方案: {scheme}. 必须是 {valid_schemes}")

        if self._color_scheme != scheme:
            self._color_scheme = scheme
            self.update()

            logger.info(f"颜色方案已更改: {scheme}", "Heatmap")

    def get_heat_data(self) -> Dict[Tuple[datetime, datetime], int]:
        """获取热力数据

        Returns:
            键为(开始时间, 结束时间)元组，值为事件数量
        """
        return self._heat_data.copy()

    def _aggregate_data(self) -> None:
        """聚合事件数据到时间单元"""
        self._heat_data.clear()
        self._max_count = 0

        if not self._events:
            return

        # 根据分辨率确定时间窗口大小
        if self._resolution == "hour":
            window = timedelta(hours=1)
            key_func = lambda dt: dt.replace(minute=0, second=0, microsecond=0)
            columns = 24  # 24小时
        elif self._resolution == "day":
            window = timedelta(days=1)
            key_func = lambda dt: dt.replace(hour=0, minute=0, second=0, microsecond=0)
            columns = 7  # 7天
        else:  # week
            window = timedelta(weeks=1)
            # 周一作为一周开始
            key_func = lambda dt: dt.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=dt.weekday())
            columns = 7  # 周一到周日

        # 聚合事件
        counts = defaultdict(int)
        for event in self._events:
            time_key = key_func(event.timestamp)
            counts[time_key] += 1

        # 转换为 (start, end) -> count 格式
        for time_key, count in counts.items():
            self._heat_data[(time_key, time_key + window)] = count
            if count > self._max_count:
                self._max_count = count

        logger.debug(
            f"数据聚合完成 [resolution={self._resolution}]: "
            f"max_count={self._max_count}, cells={len(self._heat_data)}",
            "Heatmap"
        )

    def _update_geometry(self) -> None:
        """更新组件几何信息"""
        if not self._heat_data:
            return

        # 根据分辨率计算布局
        if self._resolution == "hour":
            columns = 24
        elif self._resolution == "day":
            columns = 7
        else:  # week
            columns = 7

        rows = (len(self._heat_data) + columns - 1) // columns

        # 计算最小尺寸
        min_width = self._margin * 2 + columns * (self._cell_size + self._cell_padding)
        min_height = self._margin * 2 + rows * (self._cell_size + self._cell_padding) + self._legend_height

        self.setMinimumSize(min_width, min_height)

    def _get_color_for_count(self, count: int) -> QColor:
        """根据事件数量获取颜色

        Args:
            count: 事件数量

        Returns:
            对应的 QColor
        """
        if self._max_count == 0:
            return QColor(self.COLOR_SCHEMES[self._color_scheme][0])

        colors = self.COLOR_SCHEMES[self._color_scheme]
        num_colors = len(colors)

        # 归一化到颜色范围，确保至少是最小索引
        # 使用平方根缩放使小值更明显
        normalized = (count / self._max_count) ** 0.5  # 平方根缩放
        index = min(int(normalized * num_colors), num_colors - 1)

        # 确保至少使用第二个颜色（第一个通常是最浅的）
        index = max(index, 1)

        color_str = colors[index]
        return QColor(color_str)

    def _build_cells(self) -> None:
        """构建单元格位置映射"""
        self._cells.clear()

        if not self._heat_data:
            return

        # 按时间排序
        sorted_keys = sorted(self._heat_data.keys(), key=lambda x: x[0])

        # 根据分辨率确定列数
        if self._resolution == "hour":
            columns = 24
            row_key_func = lambda dt: dt.date()
        elif self._resolution == "day":
            columns = 7
            row_key_func = lambda dt: dt.isocalendar()[1]  # 周数
        else:  # week
            columns = 7
            row_key_func = lambda dt: dt.year * 100 + dt.isocalendar()[1]  # 年+周

        # 按行分组
        rows_dict = defaultdict(list)
        for start, end in sorted_keys:
            row_key = row_key_func(start)
            rows_dict[row_key].append((start, end))

        # 计算单元格位置
        cell_width = self._cell_size + self._cell_padding
        start_y = self._margin

        for row_idx, (_, time_pairs) in enumerate(sorted(rows_dict.items())):
            for col_idx, (start, end) in enumerate(time_pairs):
                x = self._margin + col_idx * cell_width
                y = start_y + row_idx * cell_width

                count = self._heat_data[(start, end)]
                self._cells.append({
                    'rect': QRectF(x, y, self._cell_size, self._cell_size),
                    'start': start,
                    'end': end,
                    'count': count
                })

    def paintEvent(self, event):
        """绘制热力图

        Args:
            event: 绘制事件
        """
        logger.debug(
            f"[Heatmap] paintEvent | size={self.width()}x{self.height()}, "
            f"heat_data={len(self._heat_data)}, color_scheme={self._color_scheme}"
        )

        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        # 视觉调试：使用明显的浅绿色背景
        painter.fillRect(self.rect(), QColor("#E0FFE0"))  # 浅绿色

        if not self._heat_data:
            logger.debug("[Heatmap] 无数据，显示空状态")
            self._draw_empty(painter)
            painter.end()
            return

        # 构建单元格位置
        self._build_cells()
        logger.debug(f"[Heatmap] 构建了 {len(self._cells)} 个单元格")

        # 绘制单元格
        for cell in self._cells:
            self._draw_cell(painter, cell)

        # 绘制坐标轴
        self._draw_axes(painter)

        # 绘制图例
        self._draw_legend(painter)

        # 视觉调试：绘制明显的绿色边框和文字标记
        from PyQt5.QtGui import QFont
        painter.setPen(QPen(QColor("#00FF00"), 3))
        painter.setBrush(Qt.NoBrush)
        # 在整个组件区域绘制边框
        painter.drawRect(0, 0, self.width(), self.height())

        # 绘制文字标记
        painter.setPen(QColor("#000000"))
        painter.setFont(QFont("Arial", 14, QFont.Bold))
        painter.drawText(10, 30, f"Heatmap - {len(self._cells)} cells")

        logger.debug("[Heatmap] 绘制完成")
        painter.end()

    def _draw_empty(self, painter: QPainter) -> None:
        """绘制空状态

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

    def _draw_cell(self, painter: QPainter, cell: Dict) -> None:
        """绘制单个单元格

        Args:
            painter: 绘制器
            cell: 单元格数据
        """
        rect = cell['rect']
        count = cell['count']

        # 诊断：检查单元格是否在可见区域内
        if rect.right() > self.width() or rect.bottom() > self.height():
            logger.warning(
                f"[Heatmap] 单元格超出可见区域: rect=({rect.x()}, {rect.y()}, {rect.width()}, {rect.height()}), "
                f"widget_size={self.width()}x{self.height()}",
                "Heatmap"
            )

        # 获取颜色
        color = self._get_color_for_count(count)

        # 诊断：输出颜色信息
        if self._cells.index(cell) == 0:  # 只记录第一个单元格
            logger.debug(
                f"[Heatmap] 绘制单元格: rect=({rect.x()}, {rect.y()}, {rect.width()}, {rect.height()}), "
                f"count={count}, color={color.name()}, max_count={self._max_count}",
                "Heatmap"
            )

        # 如果是悬停状态，加亮
        if self._hovered_cell and \
           self._hovered_cell[0] == cell['start'] and \
           self._hovered_cell[1] == cell['end']:
            color = color.lighter(120)

        # 绘制单元格
        painter.setBrush(QBrush(color))
        painter.setPen(QPen(QColor("#ffffff"), 1))
        painter.drawRoundedRect(rect, 2, 2)

    def _draw_axes(self, painter: QPainter) -> None:
        """绘制坐标轴标签

        Args:
            painter: 绘制器
        """
        painter.setPen(QColor("#666"))
        painter.setFont(QFont("Arial", 8))

        # 获取第一行的时间标签
        if self._resolution == "hour":
            # 绘制小时标签（0-23）
            for hour in range(0, 24, 4):  # 每4小时显示一个标签
                x = self._margin + hour * (self._cell_size + self._cell_padding)
                label = f"{hour}:00"
                painter.drawText(
                    int(x),
                    int(self._margin - 5),
                    label
                )

            # 绘制日期标签（左侧）
            row_dates = set()
            for cell in self._cells:
                date = cell['start'].date()
                if date not in row_dates:
                    row_dates.add(date)
                    y = cell['rect'].center().y()
                    label = date.strftime("%m/%d")
                    painter.drawText(
                        int(self._margin - 35),
                        int(y),
                        label
                    )

        elif self._resolution == "day":
            # 绘制星期标签
            weekdays = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
            for i, day in enumerate(weekdays):
                x = self._margin + i * (self._cell_size + self._cell_padding)
                painter.drawText(
                    int(x),
                    int(self._margin - 5),
                    day
                )

            # 绘制周数标签（左侧）
            week_numbers = set()
            for cell in self._cells:
                week_num = cell['start'].isocalendar()[1]
                if week_num not in week_numbers:
                    week_numbers.add(week_num)
                    y = cell['rect'].center().y()
                    label = f"W{week_num}"
                    painter.drawText(
                        int(self._margin - 30),
                        int(y),
                        label
                    )

        else:  # week
            # 绘制星期标签
            weekdays = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
            for i, day in enumerate(weekdays):
                x = self._margin + i * (self._cell_size + self._cell_padding)
                painter.drawText(
                    int(x),
                    int(self._margin - 5),
                    day
                )

            # 绘制月份标签（左侧）
            months = set()
            for cell in self._cells:
                month = cell['start'].strftime("%Y/%m")
                if month not in months:
                    months.add(month)
                    y = cell['rect'].center().y()
                    painter.drawText(
                        int(self._margin - 40),
                        int(y),
                        month
                    )

    def _draw_legend(self, painter: QPainter) -> None:
        """绘制颜色图例

        Args:
            painter: 绘制器
        """
        legend_y = self.height() - self._legend_height + 10
        legend_width = 200
        legend_x = (self.width() - legend_width) // 2

        # 绘制标签
        painter.setPen(QColor("#666"))
        painter.setFont(QFont("Arial", 8))
        painter.drawText(
            int(legend_x - 30),
            int(legend_y + 12),
            "少"
        )
        painter.drawText(
            int(legend_x + legend_width + 10),
            int(legend_y + 12),
            "多"
        )

        # 绘制颜色条
        colors = self.COLOR_SCHEMES[self._color_scheme]
        segment_width = legend_width / len(colors)

        for i, color_str in enumerate(colors):
            x = legend_x + i * segment_width
            painter.setBrush(QBrush(QColor(color_str)))
            painter.setPen(QPen(QColor("#ffffff"), 1))
            painter.drawRect(
                int(x),
                int(legend_y),
                int(segment_width),
                15
            )

    def mouseMoveEvent(self, event: QMouseEvent):
        """鼠标移动事件（用于悬停效果）

        Args:
            event: 鼠标事件
        """
        pos = event.pos()
        prev_hovered = self._hovered_cell

        # 查找悬停的单元格
        self._hovered_cell = None
        for cell in self._cells:
            if cell['rect'].contains(pos):
                self._hovered_cell = (cell['start'], cell['end'], cell['count'])

                # 显示 tooltip
                tooltip_text = self._format_tooltip(cell['start'], cell['end'], cell['count'])
                QToolTip.showText(event.globalPos(), tooltip_text, self)

                # 发射信号
                self.cell_hovered.emit(cell['start'], cell['end'], cell['count'])
                break

        # 如果悬停状态改变，触发重绘
        if prev_hovered != self._hovered_cell:
            self.update()

    def mousePressEvent(self, event: QMouseEvent):
        """鼠标点击事件

        Args:
            event: 鼠标事件
        """
        # 查找点击位置的单元格
        pos = event.pos()
        for cell in self._cells:
            if cell['rect'].contains(pos):
                start = cell['start']
                end = cell['end']
                count = cell['count']
                self.cell_clicked.emit(start, end, count)

                logger.info(
                    f"热力图单元格被点击: {self._format_tooltip(start, end, count)}",
                    "Heatmap"
                )
                break
        super().mousePressEvent(event)

    def leaveEvent(self, event):
        """鼠标离开事件

        Args:
            event: 事件
        """
        self._hovered_cell = None
        self.update()
        QToolTip.hideText()

    def _format_tooltip(self, start: datetime, end: datetime, count: int) -> str:
        """格式化 tooltip 文本

        Args:
            start: 开始时间
            end: 结束时间
            count: 事件数量

        Returns:
            格式化的 tooltip 文本
        """
        if self._resolution == "hour":
            time_range = start.strftime("%Y-%m-%d %H:00 - %H:59")
        elif self._resolution == "day":
            time_range = start.strftime("%Y-%m-%d (全天)")
        else:  # week
            time_range = f"{start.strftime('%Y-%m-%d')} 至 {(end - timedelta(days=1)).strftime('%Y-%m-%d')}"

        return f"时间: {time_range}\n事件数: {count}"

    def clear_data(self) -> None:
        """清除所有数据"""
        self._events.clear()
        self._heat_data.clear()
        self._max_count = 0
        self._cells.clear()
        self._hovered_cell = None
        self.update()

        logger.info("热力图数据已清除", "Heatmap")
