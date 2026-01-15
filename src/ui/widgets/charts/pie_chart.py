# -*- coding: utf-8 -*-
"""饼图组件 - 用于显示事件分布

使用 PyQt5 QPainter 实现的自定义饼图组件，支持：
- 自动计算百分比
- 合并小分类为"其他"
- 点击切片筛选
- 悬停显示 tooltip
- 高亮选中切片
- 切片分离效果
- 空心饼图（donut chart）
"""

import math
from typing import Dict, List, Optional, Tuple

from PyQt5.QtWidgets import QWidget, QVBoxLayout, QToolTip
from PyQt5.QtCore import Qt, pyqtSignal, QPointF, QRectF
from PyQt5.QtGui import (
    QPainter, QColor, QPen, QFont, QPainterPath,
    QBrush, QRadialGradient
)

from ....agent.app_logger import get_logger


logger = get_logger()


class PieChart(QWidget):
    """饼图组件 - 用于显示事件分布

    支持点击筛选、悬停提示、高亮选中等功能。
    """

    # 信号定义
    slice_clicked = pyqtSignal(str, int)  # category, count
    slice_hovered = pyqtSignal(str, int)

    # 默认颜色方案
    DEFAULT_COLORS = [
        "#3498db",  # 蓝
        "#e74c3c",  # 红
        "#2ecc71",  # 绿
        "#f39c12",  # 橙
        "#9b59b6",  # 紫
        "#1abc9c",  # 青
        "#34495e",  # 深蓝
        "#e67e22",  # 深橙
        "#95a5a6",  # 灰
        "#d35400",  # 褐
    ]

    def __init__(self, parent=None):
        """初始化饼图组件

        Args:
            parent: 父组件
        """
        super().__init__(parent)

        # 数据
        self._data: Dict[str, int] = {}
        self._processed_data: List[Dict] = []  # 处理后的数据（包含角度等信息）
        self._total: int = 0

        # 配置
        self._max_slices: int = 10
        self._colors: List[str] = self.DEFAULT_COLORS.copy()
        self._inner_radius_ratio: float = 0.0  # 0=实心, 0.5=空心
        self._explode_distance: float = 10.0  # 分离距离
        self._show_labels: bool = True
        self._show_legend: bool = True
        self._label_threshold: float = 5.0  # 小于5%不显示标签

        # 交互状态
        self._hovered_slice: Optional[str] = None
        self._selected_slice: Optional[str] = None
        self._hovered_index: int = -1

        # 缓存
        self._slice_rects: List[Tuple[QRectF, str, int]] = []  # (矩形, 分类, 数量)
        self._legend_rects: List[Tuple[QRectF, str]] = []  # (矩形, 分类)

        # 设置鼠标追踪
        self.setMouseTracking(True)

        logger.debug("饼图组件初始化完成")

    def set_data(self, data: Dict[str, int], max_slices: int = 10) -> None:
        """设置数据

        Args:
            data: 分类数据字典 {category: count}
            max_slices: 最大显示切片数，其余合并为"其他"
        """
        self._data = data.copy()
        self._max_slices = max_slices
        self._process_data()
        self.repaint()  # 强制立即重绘

        logger.debug(
            f"饼图数据更新: {len(data)}个分类, max_slices={max_slices}"
        )

    def set_colors(self, colors: List[str]) -> None:
        """设置颜色方案

        Args:
            colors: 颜色列表（十六进制字符串）
        """
        self._colors = colors.copy()
        self.update()

        logger.debug(f"颜色方案已更新: {len(colors)}种颜色")

    def set_inner_radius_ratio(self, ratio: float) -> None:
        """设置内径比例（空心饼图）

        Args:
            ratio: 内径比例（0.0=实心, 0.5=半空心, 0.8=大空心）
        """
        self._inner_radius_ratio = max(0.0, min(0.9, ratio))
        self.update()

    def set_show_labels(self, show: bool) -> None:
        """设置是否显示标签

        Args:
            show: 是否显示标签
        """
        self._show_labels = show
        self.update()

    def set_show_legend(self, show: bool) -> None:
        """设置是否显示图例

        Args:
            show: 是否显示图例
        """
        self._show_legend = show
        self.update()

    def get_selected_slice(self) -> Optional[str]:
        """获取当前选中的切片

        Returns:
            选中的分类名称，未选中返回 None
        """
        return self._selected_slice

    def highlight_slice(self, category: str) -> None:
        """高亮指定切片

        Args:
            category: 分类名称
        """
        if category in self._data:
            self._selected_slice = category
            self.update()
            logger.debug(f"高亮切片: {category}")

    def clear_highlight(self) -> None:
        """清除高亮"""
        self._selected_slice = None
        self.update()

    def _process_data(self) -> None:
        """处理数据：排序、合并小分类、计算角度"""
        if not self._data:
            self._processed_data = []
            self._total = 0
            return

        # 按数量降序排序
        sorted_items = sorted(
            self._data.items(),
            key=lambda x: x[1],
            reverse=True
        )

        # 合并小分类
        if len(sorted_items) > self._max_slices:
            main_items = sorted_items[:self._max_slices - 1]
            other_count = sum(count for _, count in sorted_items[self._max_slices - 1:])
            main_items.append(("其他", other_count))
            sorted_items = main_items

        # 计算总数
        self._total = sum(count for _, count in sorted_items)

        # 计算角度
        current_angle = 0  # 起始角度（12点钟方向）
        self._processed_data = []

        for category, count in sorted_items:
            percentage = (count / self._total * 100) if self._total > 0 else 0
            span_angle = (count / self._total * 360) if self._total > 0 else 0

            self._processed_data.append({
                'category': category,
                'count': count,
                'percentage': percentage,
                'start_angle': current_angle,
                'span_angle': span_angle,
                'end_angle': current_angle + span_angle,
            })

            current_angle += span_angle

        logger.debug(
            f"数据处理完成: {len(self._processed_data)}个切片, "
            f"总计={self._total}"
        )

    def paintEvent(self, event) -> None:
        """绘制事件"""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        if not self._processed_data:
            self._draw_empty_state(painter)
            painter.end()
            return

        # 计算绘制区域
        chart_rect = self._calculate_chart_rect()

        # 绘制切片
        self._draw_slices(painter, chart_rect)

        # 绘制标签
        if self._show_labels:
            self._draw_labels(painter, chart_rect)

        # 绘制图例
        if self._show_legend:
            self._draw_legend(painter)

        # 确保绘制完成
        painter.end()

    def _calculate_chart_rect(self) -> QRectF:
        """计算图表绘制区域

        Returns:
            图表矩形区域
        """
        rect = self.rect()

        if self._show_legend:
            # 图例在右侧，占20%宽度
            legend_width = rect.width() * 0.25
            chart_width = rect.width() - legend_width - 20  # 20px间距
            chart_rect = QRectF(10, 10, chart_width, rect.height() - 20)
        else:
            # 无图例，居中显示
            size = min(rect.width(), rect.height()) - 20
            x = (rect.width() - size) / 2
            y = (rect.height() - size) / 2
            chart_rect = QRectF(x, y, size, size)

        return chart_rect

    def _draw_empty_state(self, painter: QPainter) -> None:
        """绘制空状态

        Args:
            painter: 绘制器
        """
        painter.setPen(QColor("#999"))
        painter.setFont(QFont("Arial", 12))
        painter.drawText(
            self.rect(),
            Qt.AlignCenter,
            "暂无数据"
        )

    def _draw_slices(self, painter: QPainter, chart_rect: QRectF) -> None:
        """绘制切片

        Args:
            painter: 绘制器
            chart_rect: 图表区域
        """
        self._slice_rects = []

        center = chart_rect.center()
        radius = min(chart_rect.width(), chart_rect.height()) / 2
        inner_radius = radius * self._inner_radius_ratio

        for idx, item in enumerate(self._processed_data):
            category = item['category']
            start_angle = item['start_angle']
            span_angle = item['span_angle']

            # 计算是否需要分离
            is_selected = (category == self._selected_slice)
            is_hovered = (category == self._hovered_slice)

            offset = 0
            if is_selected:
                offset = self._explode_distance * 1.5
            elif is_hovered:
                offset = self._explode_distance

            # 计算分离方向（角度中点）
            mid_angle = math.radians(
                start_angle + span_angle / 2 - 90
            )

            slice_center = QPointF(
                center.x() + offset * math.cos(mid_angle),
                center.y() + offset * math.sin(mid_angle)
            )

            # 绘制扇形
            color = QColor(self._colors[idx % len(self._colors)])

            # 如果高亮，增加亮度
            if is_selected or is_hovered:
                color = color.lighter(120)

            painter.setBrush(QBrush(color))
            painter.setPen(QPen(QColor("#ffffff"), 2))

            # 使用 QPainterPath 绘制扇形
            path = QPainterPath()

            # 外弧起点
            start_rad = math.radians(start_angle - 90)
            end_rad = math.radians(start_angle + span_angle - 90)

            # 外弧
            path.moveTo(slice_center)
            path.arcTo(
                QRectF(
                    slice_center.x() - radius,
                    slice_center.y() - radius,
                    radius * 2,
                    radius * 2
                ),
                start_angle,
                span_angle
            )
            path.closeSubpath()

            # 如果是空心饼图，绘制内圆遮罩
            if self._inner_radius_ratio > 0:
                inner_radius = radius * self._inner_radius_ratio
                inner_path = QPainterPath()
                inner_path.addEllipse(
                    slice_center,
                    inner_radius,
                    inner_radius
                )
                path = path.subtracted(inner_path)

            painter.drawPath(path)

            # 缓存切片区域用于鼠标事件
            self._slice_rects.append((
                QRectF(
                    slice_center.x() - radius,
                    slice_center.y() - radius,
                    radius * 2,
                    radius * 2
                ),
                category,
                item['count']
            ))

    def _draw_labels(self, painter: QPainter, chart_rect: QRectF) -> None:
        """绘制标签

        Args:
            painter: 绘制器
            chart_rect: 图表区域
        """
        center = chart_rect.center()
        radius = min(chart_rect.width(), chart_rect.height()) / 2

        # 标签位置（切片外圈的 60% 处）
        label_radius = radius * 0.7

        painter.setFont(QFont("Arial", 9))
        painter.setPen(QColor("#333"))

        for item in self._processed_data:
            # 只显示大于阈值的标签
            if item['percentage'] < self._label_threshold:
                continue

            # 计算标签位置
            mid_angle = math.radians(
                item['start_angle'] + item['span_angle'] / 2 - 90
            )

            label_x = center.x() + label_radius * math.cos(mid_angle)
            label_y = center.y() + label_radius * math.sin(mid_angle)

            # 绘制标签文本
            label_text = f"{item['category']}\n{item['percentage']:.1f}%"

            # 文本矩形
            text_rect = QRectF(label_x - 30, label_y - 15, 60, 30)

            painter.drawText(
                text_rect,
                Qt.AlignCenter,
                label_text
            )

    def _draw_legend(self, painter: QPainter) -> None:
        """绘制图例

        Args:
            painter: 绘制器
        """
        self._legend_rects = []

        rect = self.rect()
        legend_x = rect.width() * 0.75 + 10
        legend_y = 20
        item_height = 25

        painter.setFont(QFont("Arial", 10))

        for idx, item in enumerate(self._processed_data):
            category = item['category']
            count = item['count']

            # 颜色块
            color_rect = QRectF(legend_x, legend_y, 15, 15)
            color = QColor(self._colors[idx % len(self._colors)])
            painter.fillRect(color_rect, color)
            painter.setPen(QPen(QColor("#333"), 1))
            painter.drawRect(color_rect)

            # 文本
            text = f"{category} ({count})"
            text_rect = QRectF(
                legend_x + 20,
                legend_y,
                100,
                15
            )
            painter.drawText(text_rect, Qt.AlignLeft | Qt.AlignVCenter, text)

            # 缓存图例区域
            self._legend_rects.append((
                QRectF(legend_x, legend_y, 120, 15),
                category
            ))

            legend_y += item_height

    def mouseMoveEvent(self, event) -> None:
        """鼠标移动事件（悬停检测）

        Args:
            event: 鼠标事件
        """
        pos = event.pos()
        old_hovered = self._hovered_slice

        # 检测是否悬停在切片上
        for rect, category, count in self._slice_rects:
            if rect.contains(pos):
                self._hovered_slice = category
                self._hovered_index = self._slice_rects.index(
                    (rect, category, count)
                )

                # 显示 tooltip
                item = next(
                    (i for i in self._processed_data
                     if i['category'] == category),
                    None
                )
                if item:
                    tooltip_text = (
                        f"{category}\n"
                        f"数量: {count}\n"
                        f"占比: {item['percentage']:.2f}%"
                    )
                    QToolTip.showText(
                        event.globalPos(),
                        tooltip_text,
                        self
                    )

                # 发送信号
                self.slice_hovered.emit(category, count)
                self.update()
                return

        # 检测是否悬停在图例上
        for rect, category in self._legend_rects:
            if rect.contains(pos):
                self._hovered_slice = category
                self.update()
                return

        # 未悬停在任何切片上
        self._hovered_slice = None
        self._hovered_index = -1
        QToolTip.hideText()

        if old_hovered != self._hovered_slice:
            self.update()

    def mousePressEvent(self, event) -> None:
        """鼠标点击事件

        Args:
            event: 鼠标事件
        """
        if event.button() != Qt.LeftButton:
            return

        pos = event.pos()

        # 检测是否点击切片
        for rect, category, count in self._slice_rects:
            if rect.contains(pos):
                self._selected_slice = category
                self.slice_clicked.emit(category, count)
                self.update()
                logger.info(f"饼图切片点击: {category} ({count})")
                return

        # 检测是否点击图例
        for rect, category in self._legend_rects:
            if rect.contains(pos):
                # 找到对应的 count
                item = next(
                    (i for i in self._processed_data
                     if i['category'] == category),
                    None
                )
                if item:
                    self._selected_slice = category
                    self.slice_clicked.emit(category, item['count'])
                    self.update()
                    logger.info(f"图例点击: {category} ({item['count']})")
                return

        # 点击空白处，取消选择
        self._selected_slice = None
        self.update()

    def leaveEvent(self, event) -> None:
        """鼠标离开事件"""
        self._hovered_slice = None
        self._hovered_index = -1
        QToolTip.hideText()
        self.update()

    def sizeHint(self) -> 'QSize':
        """推荐大小"""
        from PyQt5.QtCore import QSize
        return QSize(400, 300)

    def minimumSizeHint(self) -> 'QSize':
        """最小大小"""
        from PyQt5.QtCore import QSize
        return QSize(200, 200)
