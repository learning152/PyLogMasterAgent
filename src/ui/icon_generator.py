# -*- coding: utf-8 -*-
"""图标生成器模块

提供动态生成应用程序图标的功能：
- 正常状态图标
- 告警状态图标
- 多尺寸支持（16x16, 32x32, 48x48, 64x64, 128x128, 256x256）
"""

from typing import Optional
from pathlib import Path

from PyQt5.QtGui import (
    QPixmap, QPainter, QIcon, QImage,
    QBrush, QColor, QFont, QPen
)
from PyQt5.QtCore import Qt, QSize, QPoint


class IconGenerator:
    """图标生成器

    使用PyQt5绘图功能动态生成应用程序图标，
    不需要外部图像文件。
    """

    # 颜色定义
    COLOR_NORMAL = QColor("#4CAF50")      # 绿色 - 正常运行
    COLOR_STOPPED = QColor("#9E9E9E")     # 灰色 - 已停止
    COLOR_ALERT = QColor("#F44336")       # 红色 - 告警状态
    COLOR_WARNING = QColor("#FF9800")     # 橙色 - 警告状态
    COLOR_BACKGROUND = QColor("#263238")  # 深色背景
    COLOR_ACCENT = QColor("#00BCD4")      # 青色强调色

    @classmethod
    def create_app_icon(
        cls,
        size: int = 256,
        state: str = "normal"
    ) -> QIcon:
        """创建应用程序图标

        Args:
            size: 图标尺寸
            state: 状态（normal/stopped/alert/warning）

        Returns:
            QIcon实例
        """
        pixmap = cls._create_pixmap(size, state)
        return QIcon(pixmap)

    @classmethod
    def create_multi_size_icon(cls, state: str = "normal") -> QIcon:
        """创建多尺寸图标

        为不同显示场景生成多个尺寸的图标。

        Args:
            state: 状态（normal/stopped/alert/warning）

        Returns:
            包含多个尺寸的QIcon实例
        """
        icon = QIcon()

        # 为不同尺寸添加图标
        for size in [16, 32, 48, 64, 128, 256]:
            pixmap = cls._create_pixmap(size, state)
            icon.addPixmap(pixmap)

        return icon

    @classmethod
    def _create_pixmap(cls, size: int, state: str) -> QPixmap:
        """创建指定尺寸的像素图

        Args:
            size: 图标尺寸
            state: 状态

        Returns:
            QPixmap实例
        """
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.transparent)

        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)

        if size <= 32:
            # 小尺寸：简单的圆点
            cls._draw_simple_icon(painter, size, state)
        else:
            # 大尺寸：完整的程序图标
            cls._draw_full_icon(painter, size, state)

        painter.end()
        return pixmap

    @classmethod
    def _draw_simple_icon(cls, painter: QPainter, size: int, state: str):
        """绘制简单图标（小尺寸）

        Args:
            painter: 绘图器
            size: 尺寸
            state: 状态
        """
        # 确定颜色
        color = cls._get_state_color(state)

        # 绘制圆形背景
        painter.setBrush(QBrush(color))
        painter.setPen(Qt.NoPen)
        padding = 2 if size == 16 else 3
        painter.drawEllipse(padding, padding, size - 2*padding, size - 2*padding)

    @classmethod
    def _draw_full_icon(cls, painter: QPainter, size: int, state: str):
        """绘制完整图标（大尺寸）

        Args:
            painter: 绘图器
            size: 尺寸
            state: 状态
        """
        # 确定颜色
        main_color = cls._get_state_color(state)
        bg_color = cls.COLOR_BACKGROUND

        # 绘制圆角矩形背景
        margin = size // 16
        rect_size = size - 2 * margin
        radius = size // 8

        painter.setBrush(QBrush(bg_color))
        painter.setPen(QPen(main_color, size // 32))
        painter.drawRoundedRect(margin, margin, rect_size, rect_size, radius, radius)

        # 绘制中心状态指示器
        center_margin = size // 4
        indicator_size = size // 2
        center = size // 2

        # 绘制状态圆圈
        painter.setBrush(QBrush(main_color))
        painter.setPen(Qt.NoPen)
        painter.drawEllipse(
            center - indicator_size // 2,
            center - indicator_size // 2,
            indicator_size,
            indicator_size
        )

        # 绘制日志波形符号（在大尺寸时）
        if size >= 64:
            cls._draw_log_waveform(painter, size, main_color)

        # 绘制边框（告警状态时闪烁效果）
        if state == "alert" and size >= 48:
            pen = QPen(cls.COLOR_ALERT, size // 16)
            pen.setStyle(Qt.DashLine)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(margin, margin, rect_size, rect_size, radius, radius)

    @classmethod
    def _draw_log_waveform(cls, painter: QPainter, size: int, color: QColor):
        """绘制日志波形符号

        Args:
            painter: 绘图器
            size: 尺寸
            color: 颜色
        """
        if size < 64:
            return

        # 波形参数
        center = size // 2
        wave_width = size // 3
        wave_height = size // 8
        wave_y = center + size // 6

        # 设置画笔
        pen = QPen(color, max(2, size // 32))
        painter.setPen(pen)

        # 绘制简单的波形
        points = []
        for i in range(wave_width + 1):
            x = center - wave_width // 2 + i
            # 正弦波形状
            normalized = i / wave_width
            y = wave_y + int(wave_height * 0.3 * cls._wave_function(normalized))
            points.append(QPoint(x, y))

        for i in range(len(points) - 1):
            painter.drawLine(points[i], points[i + 1])

    @classmethod
    def _wave_function(cls, x: float) -> float:
        """波形函数

        Args:
            x: 归一化位置 [0, 1]

        Returns:
            波形值
        """
        import math
        return math.sin(x * math.pi * 2) * math.exp(-2 * (x - 0.5) ** 2)

    @classmethod
    def _get_state_color(cls, state: str) -> QColor:
        """获取状态对应的颜色

        Args:
            state: 状态字符串

        Returns:
            对应的颜色
        """
        colors = {
            "normal": cls.COLOR_NORMAL,
            "stopped": cls.COLOR_STOPPED,
            "alert": cls.COLOR_ALERT,
            "warning": cls.COLOR_WARNING,
        }
        return colors.get(state, cls.COLOR_NORMAL)

    @classmethod
    def save_icon_file(
        cls,
        path: Path,
        size: int = 256,
        state: str = "normal",
        format: str = "png"
    ) -> bool:
        """保存图标为文件

        Args:
            path: 保存路径
            size: 图标尺寸
            state: 状态
            format: 文件格式（png/ico）

        Returns:
            是否成功保存
        """
        try:
            pixmap = cls._create_pixmap(size, state)
            path.parent.mkdir(parents=True, exist_ok=True)
            pixmap.save(str(path), format.upper())
            return True
        except Exception as e:
            return False

    @classmethod
    def create_tray_icon(cls, monitoring: bool = False, alert: bool = False) -> QIcon:
        """创建系统托盘图标

        Args:
            monitoring: 是否正在监控
            alert: 是否有告警

        Returns:
            QIcon实例
        """
        if alert:
            state = "alert"
        elif monitoring:
            state = "normal"
        else:
            state = "stopped"

        return cls.create_multi_size_icon(state)

    @classmethod
    def get_logo_pixmap(cls, width: int = 200, height: int = 200) -> QPixmap:
        """获取Logo像素图

        Args:
            width: 宽度
            height: 高度

        Returns:
            QPixmap实例
        """
        pixmap = QPixmap(width, height)
        pixmap.fill(Qt.transparent)

        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing, True)

        # 绘制背景
        painter.setBrush(QBrush(cls.COLOR_BACKGROUND))
        painter.setPen(Qt.NoPen)
        radius = min(width, height) // 8
        painter.drawRoundedRect(0, 0, width, height, radius, radius)

        # 绘制Logo
        margin = min(width, height) // 4
        content_size = min(width, height) - 2 * margin

        painter.setBrush(QBrush(cls.COLOR_ACCENT))
        painter.drawEllipse(margin, margin, content_size, content_size)

        # 绘制文字
        if height >= 100:
            painter.setPen(QColor(Qt.white))
            font = QFont("Arial", max(8, height // 10))
            font.setBold(True)
            painter.setFont(font)
            painter.drawText(pixmap.rect(), Qt.AlignCenter, "LOG")

        painter.end()
        return pixmap


# 便捷函数
def get_app_icon(state: str = "normal") -> QIcon:
    """获取应用程序图标

    Args:
        state: 状态（normal/stopped/alert/warning）

    Returns:
        QIcon实例
    """
    return IconGenerator.create_multi_size_icon(state)


def get_tray_icon(monitoring: bool = False, alert: bool = False) -> QIcon:
    """获取系统托盘图标

    Args:
        monitoring: 是否正在监控
        alert: 是否有告警

    Returns:
        QIcon实例
    """
    return IconGenerator.create_tray_icon(monitoring, alert)
